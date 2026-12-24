# -*- coding: utf-8 -*-
"""Локальный умный поиск по фотографии для «Уценка Плюс».

Что умеет:
  * читает русский текст со скриншота (RapidOCR, кириллическая PP-OCRv5);
  * ищет товар по бренду, названию, мощности, модели/артикулу (нечёткое сравнение);
  * сравнивает изображение с фото каталога по DINOv2-эмбеддингам (форма, цвет, вид);
  * сначала находит тот же товар даже на другом фоне/в другом масштабе;
  * если точного товара нет — подбирает аналоги только в распознанной категории.

Все модели работают локально из каталога models/, интернет и API-ключи не нужны.
"""
import io
import gc
import json
import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("ORT_NUM_THREADS", "1")
import re
import sqlite3
import threading
import time
from collections import Counter

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps
from rapidfuzz import fuzz

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OCR_MODELS_DIR = os.path.join(BASE_DIR, "models", "ocr")
VISION_MODEL_PATH = os.path.join(BASE_DIR, "models", "vision", "dinov2_small_int8.onnx")
VISUAL_INDEX_PATH = os.path.join(BASE_DIR, "data", "visual_index.npz")

VISION_RESIZE = 256
VISION_IMAGE_SIZE = 224
VISION_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
VISION_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

_vision_session = None
_ocr_engine = None
_visual_index = None
_init_lock = threading.Lock()
_vision_lock = threading.Lock()
_ocr_lock = threading.Lock()
_search_lock = threading.RLock()
_catalog_cache = {}


# ---------- Нормализация и определение категории по тексту ----------
def norm_text(value):
    s = str(value or "").lower().replace("ё", "е").replace("\u00a0", " ")
    s = re.sub(r"[^0-9a-zа-я]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


CATEGORY_KEYWORDS = {
    "Газовые панели": ["газовая панель", "газовая варочная", "газовая плит", "газовые панели"],
    "Посудомоечные машины": ["посудомоеч", "посудомойк", "посудомойка"],
    "Духовые шкафы": ["духовой шкаф", "духовые шкафы", "духовка"],
    "Вытяжки": ["вытяжк", "вытяжной шкаф"],
    "Полотенцесушители": ["полотенцесушител"],
    "Раковины": ["раковин"],
    "Смесители": ["смесител"],
    "Стиральные машины": ["стиральная машин", "стиральн"],
    "Сушильные машины": ["сушильная машин", "сушильн"],
    "Морозильные лари": ["морозильный лар", "морозильн лар", "ларь", "морозильник"],
    "Холодильники": ["холодильник", "холодильн"],
    "Обогреватели и конвекторы": ["обогреват", "конвектор", "маслонаполненный радиатор", "радиатор отопления", "тепловентилятор", "тепловая пушка"],
    "Вентиляторы": ["вентилятор"],
    "Фены и стайлеры": ["фен расчес", "фен", "стайлер", "выпрямител", "щипцы для волос"],
    "Утюги": ["утюг", "утюж", "паровой утюг"],
    "Чайники и термопоты": ["чайник", "термопот"],
    "Машинки для стрижки и эпиляторы": ["машинка для стрижки", "эпилятор", "триммер", "электробритв"],
    "Аэрогрили": ["аэрогрил"],
    "Увлажнители воздуха": ["увлажнител"],
    "Весы": ["весы", "весов"],
    "Блендеры и кухонные процессоры": ["блендер", "кухонный процессор", "измельчител"],
    "Кофеварки": ["кофеварк", "кофемашин", "кофеварка"],
    "Отпариватели и парогенераторы": ["отпариват", "парогенератор"],
    "Миксеры": ["миксер"],
    "Плитки и мелкая техника": ["электроплит", "плитка электрическ", "настольная плит"],
    "Соковыжималки": ["соковыжим"],
    "Мясорубки": ["мясорубк"],
    "Пылесосы": ["пылесос"],
    "Тостеры и вафельницы": ["тостер", "вафельниц"],
    "Водонагреватели": ["водонагреват", "бойлер"],
}
VIRTUAL_CATEGORY_KEYWORDS = {
    "Микроволновки": ["микроволнов", "свч печ", "свч"],
    "Мультиварки": ["мультиварк"],
}
RELATED_CATEGORIES = {
    "Микроволновки": ["Духовые шкафы", "Аэрогрили", "Тостеры и вафельницы"],
    "Мультиварки": ["Аэрогрили", "Блендеры и кухонные процессоры", "Кофеварки"],
}


def _keyword_hit(text, keyword):
    keyword = norm_text(keyword)
    if not keyword:
        return 0
    if " " in keyword:
        return 1 if keyword in text else 0
    if len(keyword) <= 3:
        return sum(1 for w in text.split() if w.startswith(keyword))
    return 1 if keyword in text else 0


def detect_text_categories(ocr_text):
    """Вернуть [(название категории, сила совпадения)] по словам в распознанном тексте."""
    q = norm_text(ocr_text)
    if not q:
        return []
    hits = []
    for name, kws in CATEGORY_KEYWORDS.items():
        score = sum(_keyword_hit(q, kw) for kw in kws)
        if score:
            hits.append((name, score))
    for name, kws in VIRTUAL_CATEGORY_KEYWORDS.items():
        score = sum(_keyword_hit(q, kw) for kw in kws)
        if score:
            hits.append((name, score))
    hits.sort(key=lambda x: -x[1])
    return hits


# ---------- Загрузка локальных моделей ----------
def _get_ocr():
    global _ocr_engine
    if _ocr_engine is None:
        with _init_lock:
            if _ocr_engine is None:
                from rapidocr import ModelType, OCRVersion, RapidOCR
                # В каталоге models/ocr лежат ровно три скачанные модели RapidOCR.
                _ocr_engine = RapidOCR(params={
                    "Rec.lang_type": "cyrillic",
                    "Rec.model_type": ModelType.MOBILE,
                    "Rec.ocr_version": OCRVersion.PPOCRV5,
                    "Det.lang_type": "ch",
                    "Global.model_root_dir": OCR_MODELS_DIR,
                    "Global.log_level": "error",
                    # Layero Free = 256 МБ. Не раздуваем большие снимки и не
                    # обрабатываем десятки текстовых строк одним пакетом:
                    # это ограничивает пиковую память OCR при том же качестве.
                    "Det.limit_type": "max",
                    "Det.limit_side_len": 512,
                    "Rec.rec_batch_num": 1,
                    "Cls.cls_batch_num": 1,
                    "EngineConfig.onnxruntime.intra_op_num_threads": 1,
                    "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                })
    return _ocr_engine


def release_models():
    """Освободить тяжёлую визуальную модель после запроса (Layero Free = 256 МБ).

    Вызывается под _search_lock из веб-маршрута. Следующий поиск загрузит модели
    заново за секунду, зато между запросами сайт занимает около 170 МБ, а не
    210+ МБ, и может работать параллельно с обычными страницами без OOM.
    OCR-движок остаётся тёплым: его повторная загрузка давала нежелательный пик.
    """
    global _vision_session
    _vision_session = None
    gc.collect()
    # Linux (Layero): вернуть освобождённую нативную память ONNX/glibc ОС,
    # чтобы длинная серия фото-поисков не накапливала зарезервированные арены.
    try:
        if os.name == "posix":
            import ctypes
            ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


def _get_vision():
    global _vision_session
    if _vision_session is None:
        with _init_lock:
            if _vision_session is None:
                ort.set_default_logger_severity(3)
                # Layero Free: 256 МБ на весь процесс. DINOv2-small INT8 занимает
                # заметно меньше CLIP ViT-B/32, а для узнавания конкретного товара
                # (а не только типа) подходит лучше. Арену памяти отключаем.
                opts = ort.SessionOptions()
                opts.intra_op_num_threads = 1
                opts.inter_op_num_threads = 1
                opts.enable_cpu_mem_arena = False
                _vision_session = ort.InferenceSession(VISION_MODEL_PATH, sess_options=opts, providers=["CPUExecutionProvider"])
    return _vision_session


def _get_visual_index():
    global _visual_index
    if _visual_index is None:
        with _init_lock:
            if _visual_index is None:
                raw = np.load(VISUAL_INDEX_PATH, allow_pickle=False)
                _visual_index = (raw["product_ids"].astype(np.int32), raw["embeddings"].astype(np.float32),
                                 [str(x) for x in raw["image_paths"].tolist()])
    return _visual_index


def _open_rgb(data):
    if isinstance(data, Image.Image):
        img = data
    else:
        img = Image.open(io.BytesIO(data) if isinstance(data, (bytes, bytearray)) else data)
    img = ImageOps.exif_transpose(img)
    if getattr(img, "is_animated", False):
        img.seek(0)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        bg.alpha_composite(rgba)
        img = bg
    return img.convert("RGB")


def _embed_vision(data, image=None):
    img = image if image is not None else _open_rgb(data)
    w, h = img.size
    # Предобработка onnx-community/dinov2-small: RGB, короткая сторона 256,
    # центральный кроп 224, нормализация ImageNet.
    ratio = VISION_RESIZE / min(w, h)
    nw, nh = max(VISION_RESIZE, round(w * ratio)), max(VISION_RESIZE, round(h * ratio))
    img = img.resize((nw, nh), Image.Resampling.BICUBIC)
    left, top = (nw - VISION_IMAGE_SIZE) // 2, (nh - VISION_IMAGE_SIZE) // 2
    img = img.crop((left, top, left + VISION_IMAGE_SIZE, top + VISION_IMAGE_SIZE))
    arr = np.asarray(img, dtype=np.float32) / 255.0
    arr = (arr - VISION_MEAN) / VISION_STD
    arr = arr.transpose(2, 0, 1)[None]
    session = _get_vision()
    with _vision_lock:
        out = session.run(None, {"pixel_values": arr})[0][0, 0]
    out = np.asarray(out, dtype=np.float32)
    return out / max(1e-9, float(np.linalg.norm(out)))


def _foreground_square(data):
    """Для карточек на белом фоне вырезать самый крупный объект и вписать в квадрат.

    Это помогает узнать тот же товар на скриншоте с крупным текстом, даже если модель
    не прочиталась OCR. Для обычных цветных фотографий возвращает None.
    """
    try:
        img = _open_rgb(data)
        arr = np.asarray(img)
        h, w = arr.shape[:2]
        if w < 100 or h < 100:
            return None
        white_frac = float((arr.min(axis=2) > 238).mean())
        if not (0.25 <= white_frac <= 0.97):
            return None
        import cv2
        mask = (arr.min(axis=2) < 235).astype(np.uint8) * 255
        n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
        if n <= 1:
            return None
        best_i = max(range(1, n), key=lambda i: int(stats[i, cv2.CC_STAT_AREA]))
        x, y, bw, bh, area = [int(v) for v in stats[best_i]]
        if area < 1200 or bw < 80 or bh < 60:
            return None
        # Если фон не белый, а почти весь кадр — связная картинка, квадрат не нужен.
        if bw * bh > 0.96 * w * h:
            return None
        crop = img.crop((x, y, x + bw, y + bh))
        side = max(crop.size) + 50
        canvas = Image.new("RGB", (side, side), (255, 255, 255))
        canvas.paste(crop, ((side - crop.width) // 2, (side - crop.height) // 2))
        return canvas
    except Exception:
        return None


def read_text(data):
    """Вернуть (строки_OCR, склеенный_текст)."""
    try:
        with _ocr_lock:
            result = _get_ocr()(data)
        txts = getattr(result, "txts", None) or []
        scores = getattr(result, "scores", None) or []
        lines = []
        for i, t in enumerate(txts):
            s = str(t).strip()
            if not s:
                continue
            try:
                sc = float(scores[i])
            except Exception:
                sc = 1.0
            lines.append({"text": s, "score": round(sc, 3)})
        return lines, " ".join(x["text"] for x in lines)
    except Exception:
        return [], ""


def thumbnail(data, max_side=240):
    """Вернуть (jpeg_bytes, data_uri) уменьшенной копии загруженного фото."""
    import base64
    img = _open_rgb(data)
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82)
    raw = buf.getvalue()
    return raw, "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")


# ---------- Каталог, товарные признаки ----------
def get_catalog(db_path=None):
    db_path = db_path or os.path.join(BASE_DIR, "ucenka.db")
    try:
        mtime = os.path.getmtime(db_path)
    except OSError:
        mtime = 0
    cached = _catalog_cache.get(db_path)
    if cached and cached[0] == mtime:
        return cached[1]
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    rows = con.execute("""select p.id,p.name,p.brand,p.category_id,p.price,p.ozon_price,p.wb_price,
                          p.quantity,c.name as category_name
                          from product p left join category c on c.id=p.category_id order by p.id""").fetchall()
    con.close()
    catalog = [dict(r) for r in rows]
    _catalog_cache[db_path] = (mtime, catalog)
    return catalog


def _power_number(product_name):
    s = norm_text(product_name).replace(" ", "")
    m = re.search(r"(\d{3,4})(?:вт|w|вт\b)", s)
    return m.group(1) if m else ""


def _model_tokens(product_name):
    out = []
    for tok in re.findall(r"[A-Za-zА-Яа-я0-9][A-Za-zА-Яа-я0-9./-]{3,}", product_name or ""):
        # Артикулы и модели техники записаны латиницей: SC-SI30K82, WMD61212, T-EK27G05.
        # Русские слова вроде «утюг2800вт» не считаем артикулом.
        if re.search(r"[А-Яа-яЁё]", tok):
            continue
        compact = re.sub(r"[^0-9a-zа-я]+", "", tok.lower())
        if len(compact) >= 4 and any(ch.isdigit() for ch in compact) and any(ch.isalpha() for ch in compact):
            out.append(compact)
    return out


def _compact(value):
    return re.sub(r"[^0-9a-zа-я]+", "", norm_text(value))


def _pretty_model(product_name, compact):
    for tok in re.findall(r"[A-Za-z0-9][A-Za-z0-9./-]{3,}", product_name or ""):
        if re.search(r"[А-Яа-яЁё]", tok):
            continue
        if _compact(tok) == compact:
            return tok
    return compact.upper() if compact else ""


def _extract_models_from_text(ocr_text, catalog):
    ocr_compact = _compact(ocr_text)
    matched = []
    for p in catalog:
        for tok in _model_tokens(p["name"]):
            if tok in ocr_compact and tok not in matched:
                matched.append(tok)
    return matched


def text_product_scores(ocr_text, catalog):
    """Сопоставить распознанный текст с названиями товаров. Возвращает список по убыванию."""
    q = norm_text(ocr_text)
    if len(q) < 2:
        return [], {"brands": [], "powers": [], "models": []}
    qcompact = _compact(q)
    brands = sorted({norm_text(p.get("brand")) for p in catalog if p.get("brand")}, key=len, reverse=True)
    found_brands = [b for b in brands if len(b) >= 3 and b in q]
    q_powers = re.findall(r"(\d{3,4})\s*(?:вт|w|bt|rt)\b", q)
    # В тексте без пробелов (например, «утюг2800вт») граница слова после Вт может отсутствовать.
    if not q_powers:
        q_powers = re.findall(r"(\d{3,4})\s*(?:вт|w|bt|rt)", q)
    models = _extract_models_from_text(q, catalog)
    rows = []
    for p in catalog:
        name_norm = norm_text(p["name"])
        if not name_norm:
            continue
        ts = float(fuzz.token_set_ratio(q, name_norm))
        ratio = float(fuzz.ratio(q, name_norm))
        token_sort = float(fuzz.token_sort_ratio(q, name_norm))
        base = 0.72 * ts + 0.18 * ratio + 0.10 * token_sort
        brand_matched = False
        bn = norm_text(p.get("brand"))
        if bn and len(bn) >= 3 and any(b in q for b in found_brands if b == bn):
            brand_matched = True
        elif bn and len(bn) >= 4 and bn in q:
            brand_matched = True
        power = _power_number(p["name"])
        power_matched = bool(power and power in q_powers)
        model_matched = any(tok in qcompact for tok in _model_tokens(p["name"]))
        score = base
        if brand_matched: score += 6
        if power_matched: score += 7
        if model_matched: score += 22
        rows.append({
            "product_id": p["id"], "score": round(score, 2), "base": round(base, 2),
            "similarity": round(base / 100.0, 4), "brand_matched": brand_matched,
            "power_matched": power_matched, "model_matched": model_matched,
            "category_id": p.get("category_id"),
        })
    rows.sort(key=lambda r: (-r["score"], r["product_id"]))
    return rows, {"brands": found_brands, "powers": q_powers, "models": models}


def visual_product_scores(image_data):
    ids, emb, _ = _get_visual_index()
    sims = emb @ _embed_vision(image_data)
    # Дополнительная попытка: товар как главный объект на белом фоне (скриншоты карточек).
    focused = _foreground_square(image_data)
    if focused is not None:
        try:
            sims = np.maximum(sims, emb @ _embed_vision(image_data, image=focused))
        except Exception:
            pass
    best = {}
    for pid, sim in zip(ids.tolist(), sims.tolist()):
        if pid not in best or sim > best[pid]:
            best[pid] = float(sim)
    return sorted(((pid, s) for pid, s in best.items()), key=lambda x: -x[1])


def _visual_category(visual_rank, catalog_by_id):
    votes = {}
    for pid, sim in visual_rank[:10]:
        p = catalog_by_id.get(pid)
        if not p or not p.get("category_id"):
            continue
        votes[p["category_id"]] = votes.get(p["category_id"], 0.0) + max(0.0, sim) ** 5
    if not votes:
        return None, []
    order = sorted(votes.items(), key=lambda x: -x[1])
    return order[0][0], [cid for cid, _ in order]


def _product_meta_for_text_score(p, info):
    """Совпадение характеристик: бренд, мощность и содержательные слова OCR."""
    hits = 0.0
    bn = norm_text(p.get("brand"))
    if bn and any(b == bn for b in info.get("brands", [])):
        hits += 1.0
    pw = _power_number(p.get("name"))
    if pw and pw in info.get("powers", []):
        hits += 1.0
    return hits


def search_image(data, db_path=None, limit=24):
    """Полный анализ фото. Файл никуда не отправляется и на диск не сохраняется."""
    catalog = get_catalog(db_path)
    by_id = {p["id"]: p for p in catalog}
    by_cat = {}
    for p in catalog:
        by_cat.setdefault(p.get("category_id"), []).append(p)
    lines, ocr_text = read_text(data)
    detected = detect_text_categories(ocr_text)
    text_rank, text_info = text_product_scores(ocr_text, catalog)
    visual_rank = visual_product_scores(data)
    vis_map = dict(visual_rank)
    visual_cat_id, visual_cats = _visual_category(visual_rank, by_id)

    predicted_cat_id = None
    predicted_cat_name = ""
    category_source = ""
    # Надёжно используем OCR-категорию только если она одна лидирует. Если на картинке
    # просто интерфейс с перечнем категорий, не выбираем случайную из них.
    if detected:
        best_det_score = detected[0][1]
        best_det = [name for name, sc in detected if sc == best_det_score]
        if len(best_det) == 1:
            name = best_det[0]
            real = next((p["category_id"] for p in catalog if p.get("category_name") == name and p.get("category_id")), None)
            if real:
                predicted_cat_id, predicted_cat_name, category_source = real, name, "ocr"
            else:
                # Виртуальная категория (например, Микроволновки), которой пока нет в каталоге.
                predicted_cat_name, category_source = name, "ocr"
    if not predicted_cat_name and visual_cat_id:
        predicted_cat_id = visual_cat_id
        predicted_cat_name = next((p.get("category_name") or "" for p in catalog if p.get("category_id") == visual_cat_id), "")
        category_source = "visual"

    # --- 1. Полное совпадение по прочитанному названию/модели/артикулу ---
    exact = []
    top_text = None
    filtered_text = [r for r in text_rank if not predicted_cat_id or r["category_id"] == predicted_cat_id]
    if filtered_text:
        top_text = filtered_text[0]
        second_score = filtered_text[1]["score"] if len(filtered_text) > 1 else 0
        strong_name = top_text["base"] >= 72 and top_text["score"] >= 82
        strong_margin = (top_text["score"] - second_score) >= 4.0
        # Точное совпадение артикула/модели — очень сильный признак, даже если остальной
        # текст описания сильно отличается от краткого названия в каталоге.
        strong_model = top_text["model_matched"] and top_text["score"] >= 82
        if (strong_name and strong_margin) or strong_model:
            exact.append({"product_id": top_text["product_id"], "reason": "ocr", "score": top_text["score"],
                          "distance": 0, "exact": True, "method": "Название и характеристики распознаны со скриншота"})

    # --- 2. Полное совпадение по визуальному эмбеддингу (другое фото/фон/масштаб) ---
    if not exact and visual_rank:
        best_pid, best_sim = visual_rank[0]
        second_sim = visual_rank[1][1] if len(visual_rank) > 1 else 0.0
        # DINOv2-small: пороги откалиброваны на 120 случайных товарах с поворотами,
        # затемнением, уменьшением и размытием. Уверенное совпадение требует заметного
        # отрыва от следующего товара; буквально то же фото узнаётся при sim >= .975.
        gap = best_sim - second_sim
        confident = (best_sim >= 0.975 or (best_sim >= 0.900 and gap >= 0.030)
                     or (best_sim >= 0.840 and gap >= 0.050) or (best_sim >= 0.780 and gap >= 0.100))
        if confident:
            p = by_id.get(best_pid)
            if p:
                exact.append({"product_id": best_pid, "reason": "visual", "score": round(best_sim * 100, 2),
                              "distance": round(1 - best_sim, 4), "exact": True,
                              "method": "Товар совпал по форме и визуальным признакам"})
                predicted_cat_id = p.get("category_id")
                predicted_cat_name = p.get("category_name") or predicted_cat_name
                category_source = "visual"
    exact_ids = {x["product_id"] for x in exact}
    if exact:
        p = by_id[exact[0]["product_id"]]
        predicted_cat_id = p.get("category_id") or predicted_cat_id
        predicted_cat_name = p.get("category_name") or predicted_cat_name

    # --- 3. Похожие/аналоги только в нужной категории ---
    candidates = []
    if predicted_cat_id:
        candidates = [p for p in by_cat.get(predicted_cat_id, []) if p["id"] not in exact_ids]
    similar = []
    if candidates:
        ts_map = {r["product_id"]: r for r in text_rank}
        for p in candidates:
            vis = float(vis_map.get(p["id"], 0.0))
            t = ts_map.get(p["id"], {})
            # Характеристики важнее для товаров той же категории; визуал — для формы/цвета.
            attr = _product_meta_for_text_score(p, text_info)
            combined = vis + 0.075 * float(t.get("base", 0.0)) / 100.0 + 0.018 * attr
            if t.get("model_matched"): combined += 0.05
            similar.append({"product_id": p["id"], "score": round(combined, 4), "visual": round(vis, 4),
                            "text_score": t.get("score", 0), "reason": "same_category", "exact": False})
        similar.sort(key=lambda x: -x["score"])
    similar = similar[:max(0, limit - len(exact))]
    # Если аналогов в категории нет, вернём ближайшие родственные названия категорий.
    related_names = []
    if not candidates:
        if predicted_cat_name in RELATED_CATEGORIES:
            related_names = RELATED_CATEGORIES[predicted_cat_name]
        else:
            for cid in visual_cats:
                if cid == predicted_cat_id: continue
                nm = next((p.get("category_name") or "" for p in catalog if p.get("category_id") == cid), "")
                if nm and nm not in related_names: related_names.append(nm)
        related_names = related_names[:4]
    best_pid_for_info = exact[0]["product_id"] if exact else (similar[0]["product_id"] if similar else None)
    best_product = by_id.get(best_pid_for_info) if best_pid_for_info else None
    recognized_model = ""
    if exact and exact[0]["reason"] == "ocr" and top_text and top_text.get("model_matched"):
        recognized_model = next((m for m in _model_tokens(by_id[exact[0]["product_id"]]["name"]) if m in _compact(ocr_text)), "")
    if not recognized_model and best_product and exact:
        toks = _model_tokens(best_product["name"])
        recognized_model = _pretty_model(best_product["name"], toks[0]) if toks else ""
    elif recognized_model and best_product and exact:
        recognized_model = _pretty_model(best_product["name"], recognized_model)
    return {
        "ocr_lines": lines, "ocr_text": ocr_text, "brand": text_info["brands"][0] if text_info["brands"] else "",
        "powers": text_info["powers"], "models_read": text_info["models"], "model": recognized_model,
        "recognized_title": best_product["name"] if (best_product and exact) else (ocr_text[:300] if ocr_text else ""),
        "detected_types": [x[0] for x in detected], "predicted_category_id": predicted_cat_id,
        "predicted_category_name": predicted_cat_name, "category_source": category_source,
        "exact": exact, "similar": similar, "no_exact": not bool(exact), "related_category_names": related_names,
        "visual_top": [{"product_id": pid, "score": round(sim, 4)} for pid, sim in visual_rank[:5]],
    }


# ---------- Текстовый живой поиск и подсказки ----------
DEFAULT_POPULAR = ["утюг", "чайник", "холодильник", "пылесос", "фен", "мультиварка"]


def live_text_search(query, catalog, limit=24, brand=None):
    """Живой поиск с 2 букв: частичные слова, формы, опечатки; только товары и бренды в подсказках."""
    q = norm_text(query)
    if len(q) < 2:
        return {"query": q, "product_ids": [], "total": 0, "suggestions": [], "brands": []}
    bfilter = norm_text(brand) if brand else ""
    scored = []
    for p in catalog:
        name = norm_text(p["name"])
        brand_norm = norm_text(p.get("brand"))
        hay = " ".join(x for x in (name, brand_norm, norm_text(p.get("category_name"))) if x)
        if not hay:
            continue
        sc = float(fuzz.WRatio(q, hay))
        if q in hay:
            sc = max(sc, 93.0 + (8.0 if name.startswith(q) else 0.0) + (6.0 if brand_norm.startswith(q) else 0.0))
        # Частичное совпадение с началом слов: «холоди» → «холодильник», «чайни» → «чайники».
        word_scores = []
        for token in q.split():
            best = 0.0
            for w in hay.split():
                if w.startswith(token): best = max(best, 100.0)
                elif token in w: best = max(best, 90.0)
                else:
                    cut = 100.0 if len(token) > 4 else 72.0
                    best = max(best, float(fuzz.ratio(token, w)))
            word_scores.append(best)
        if word_scores:
            sc = max(sc, sum(word_scores) / len(word_scores))
        # Штраф за слишком короткое/случайное совпадение одной-двух букв.
        if len(q) <= 3 and not any(w.startswith(q) for w in hay.split()):
            sc -= 25
        if bfilter and brand_norm != bfilter:
            continue
        if sc >= 70:
            scored.append((sc, p))
    scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    product_ids = [p["id"] for _, p in scored[:limit]]
    # Подсказки: только названия товаров и бренды.
    brands = sorted({p.get("brand") or "" for p in catalog if p.get("brand")})
    brand_matches = []
    for b in brands:
        bn = norm_text(b)
        bs = float(fuzz.WRatio(q, bn))
        if bn.startswith(q): bs = max(bs, 100.0)
        if q in bn and len(q) / max(1, len(bn)) >= 0.35: bs = max(bs, 96.0)
        if bs >= 76: brand_matches.append((bs, b))
    brand_matches.sort(reverse=True)
    suggestions = [{"type": "brand", "label": b, "value": b, "score": round(s, 1)} for s, b in brand_matches[:4]]
    # Названия: уникальные, лучшие по совпадению. Для очень короткого ввода — только начинающиеся/содержащие ввод.
    seen_names = set()
    for sc, p in scored:
        if len(suggestions) >= 10: break
        nm = p["name"].strip()
        key = norm_text(nm)
        if key in seen_names: continue
        if len(q) <= 3 and q not in key: continue
        seen_names.add(key)
        suggestions.append({"type": "product", "label": nm, "value": nm, "product_id": p["id"], "score": round(sc, 1)})
    return {"query": q, "product_ids": product_ids, "total": len(scored), "suggestions": suggestions,
            "brands": [b for _, b in brand_matches[:4]]}
