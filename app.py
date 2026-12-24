import os
import re
import json
import html
import uuid
import sqlite3
import io
import time
import shutil
import hashlib
import hmac
import secrets
import smtplib
from email.message import EmailMessage
import urllib.request
import urllib.parse
import requests
from datetime import datetime, timedelta

from flask import (
    Flask, render_template, request, jsonify, Response,
    redirect, url_for, session, flash
)
from werkzeug.security import generate_password_hash, check_password_hash

from config import Config
from models import (
    db, Category, Product, Lead, StockMovement,
    User, Favorite, CartItem, Order, OrderItem,
    Review, Question, NewsPromo, ProductView, SearchEvent, SearchHistory,
    OAuthIdentity, PasswordResetToken
)
import smart_search
from collections import Counter
from sqlalchemy import func, or_, text
from sqlalchemy.types import Boolean, DateTime, JSON
from werkzeug.middleware.proxy_fix import ProxyFix
from PIL import Image, ImageOps, UnidentifiedImageError
from flask_admin import Admin, BaseView, expose
from flask_admin.contrib.sqla import ModelView
from flask_admin.theme import Bootstrap4Theme
from wtforms import FloatField

app = Flask(__name__)
app.config.from_object(Config)
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=365)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
db.init_app(app)
AVATAR_DIR = os.path.join(app.root_path, "static", "uploads", "avatars")
os.makedirs(AVATAR_DIR, exist_ok=True)

GROUPS = [
    {"slug": "all", "name": "Все товары", "emoji": "🛒", "sub": []},
    {"slug": "kitchen", "name": "Для кухни", "emoji": "🍳", "sub": [
        ("dishwashers", "Посудомоечные машины", ["посудомоеч"]),
        ("kettles", "Чайники и термопоты", ["чайник", "термопот"]),
        ("blenders", "Блендеры и процессоры", ["блендер", "процессор", "измельчител"]),
        ("kitchen_scales", "Кухонные весы", ["кухонные весы", "ks57"]),
        ("meatgrinders", "Мясорубки", ["мясорубк"]),
        ("airfryers", "Аэрогрили", ["аэрогрил"]),
        ("toasters", "Тостеры и вафельницы", ["тостер", "вафельниц"]),
        ("coffee", "Кофеварки", ["кофеварк"]),
        ("juicers", "Соковыжималки", ["соковыжималк"]),
        ("hoods", "Вытяжки", ["вытяжк"]),
        ("ovens", "Духовые шкафы", ["духовой шкаф"]),
        ("gas_panels", "Газовые панели", ["газовая панел"]),
        ("microwaves", "Микроволновки", ["микроволнов", "свч"]),
    ]},
    {"slug": "home", "name": "Для дома", "emoji": "🏠", "sub": [
        ("heaters", "Обогреватели и конвекторы", ["обогреват", "конвектор", "радиатор", "тепловентилятор", "тепловая пушка"]),
        ("floor_scales", "Напольные весы", ["напольные весы", "bs33"]),
        ("irons", "Утюги", ["утюг", "si30", "ksi"]),
        ("hair_dryers", "Фены и стайлеры", ["фен", "стайлер", "выпрямител", "щипцы", "has73", "hd70", "hs60"]),
        ("steamers", "Отпариватели", ["отпариват", "парогенератор", "gs130", "gs135", "hgs"]),
        ("humidifiers", "Увлажнители воздуха", ["увлажнител", "ah986", "hu3", "hu4", "hu6"]),
        ("fans", "Вентиляторы", ["вентилятор", "охладитель", "df111", "sf111", "tf3218", "bf28"]),
        ("vacuums", "Пылесосы", ["пылесос", "vc80", "vch"]),
        ("towel_warmers", "Полотенцесушители", ["полотенцесушител", "wtw"]),
        ("shoe_dryers", "Сушилки для обуви", ["сушилка для обуви", "sd40002"]),
        ("window_washers", "Роботы-мойщики окон", ["робот-мойщик", "wr10"]),
        ("irrigators", "Ирригаторы", ["ирригатор", "wf04"]),
    ]},
    {"slug": "plumbing", "name": "Сантехника", "emoji": "🚿", "sub": [
        ("water_heaters", "Водонагреватели", ["водонагреват", "накопительный", "проточный", "swh", "whel", "t-wi", "t-wss"]),
        ("mixers", "Смесители", ["смесител"]),
        ("sinks", "Раковины", ["раковина", "wks"]),
        ("towel_warmers_pl", "Полотенцесушители", ["полотенцесушител", "wtw"]),
        ("filters", "Фильтры и аксессуары", ["фильтр"]),
    ]},
    {"slug": "electronics", "name": "Электроника", "emoji": "📺", "sub": [
        ("tv", "Телевизоры", ["телевизор", "tv"]),
        ("music", "Музыкальные центры", ["музыкальный центр"]),
        ("speakers", "Bluetooth-колонки", ["колонк", "speaker"]),
        ("laptops", "Ноутбуки", ["ноутбук", "laptop"]),
    ]},
    {"slug": "large", "name": "Крупная бытовая техника", "emoji": "🧺", "sub": []},
    {"slug": "small", "name": "Мелкая бытовая техника", "emoji": "🔌", "sub": []},
    {"slug": "gifts_women", "name": "Подарки для девушек", "emoji": "🎁", "sub": []},
    {"slug": "gifts_men", "name": "Подарки для мужчин", "emoji": "🎁", "sub": []},
]

PLUMBING_BLACKLIST = ["чайник", "термопот", "блендер", "мясоруб", "утюг", "фен", "весы", "тостер", "аэрогрил", "вентилятор", "увлажнител", "соковыжим", "кофевар", "вафельниц", "эпилятор", "машинка для стрижки", "отпариват", "измельчител", "пылесос", "радиатор", "конвектор", "обогреват", "микроволнов", "духовой шкаф", "вытяжк", "посудомоеч", "стиральн", "холодильник"]

LARGE_KEYWORDS = ["стиральн", "сушильн", "холодильник", "морозильн", "посудомоеч", "духовой шкаф", "вытяжк", "плита", "панель", "газовая панел"]
SMALL_KEYWORDS = ["чайник", "утюг", "фен", "кухонные весы", "блендер", "мясорубк", "тостер", "аэрогрил", "вентилятор", "увлажнител", "весы", "соковыжималк", "кофеварк", "вафельниц", "термопот", "эпилятор", "машинка для стрижки", "отпариват", "измельчител", "пылесос"]
WOMEN_KEYWORDS = ["фен", "фен-расчес", "стайлер", "выпрямител", "щипцы", "увлажнител", "отпариват", "эпилятор", "напольные весы"]
MEN_KEYWORDS = ["машинка для стрижки", "триммер", "электробритв", "мясорубк", "колонк", "аэрогрил", "тепловая пушка"]

RELEVANCE_WEIGHTS = [
    ("стиральн", 100), ("холодильник", 95), ("чайник", 90), ("вытяжк", 85),
    ("посудомоеч", 82), ("фен", 80), ("утюг", 78), ("водонагреват", 76),
    ("блендер", 74), ("мясорубк", 72), ("обогреват", 70), ("конвектор", 68),
    ("пылесос", 66), ("сушильн", 64), ("вентилятор", 62), ("увлажнител", 60),
    ("весы", 58), ("тостер", 56), ("аэрогрил", 55), ("стайлер", 53),
    ("выпрямител", 51), ("щипцы", 49), ("соковыжималк", 47),
    ("машинка для стрижки", 46), ("отпариват", 45), ("кофеварк", 43),
    ("вафельниц", 41), ("эпилятор", 39), ("термопот", 48),
    ("микроволнов", 75), ("телевизор", 90), ("ноутбук", 85), ("колонка", 60),
    ("морозильн", 60), ("радиатор", 55), ("тепловентилятор", 50),
    ("тепловая пушка", 45), ("полотенцесушител", 45), ("смесител", 44),
    ("раковина", 42), ("кухонные весы", 52), ("измельчител", 40),
]

def norm_search(s):
    s = str(s or "").lower().replace("ё", "е").replace("\u00a0", " ")
    s = re.sub(r"[^0-9a-zа-я]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s

def search_matches(query, *fields):
    q = norm_search(query)
    if not q: return True
    hay = " ".join(norm_search(f) for f in fields if f)
    tokens = [t for t in q.split() if t]
    if tokens and all(t in hay for t in tokens): return True
    return q.replace(" ", "") in hay.replace(" ", "")

def guess_category(p):
    try:
        if p.category and p.category.name and p.category.name != "Прочее":
            return p.category.name
    except Exception:
        pass
    n = (p.name or "").lower()
    rules = [
        ("посудомоеч", "Посудомоечные машины"), ("вытяжк", "Вытяжки"),
        ("стиральн", "Стиральные машины"), ("сушильн", "Сушильные машины"),
        ("холодильник", "Холодильники"), ("морозильн", "Морозильные лари"),
        ("полотенцесушител", "Полотенцесушители"), ("раковин", "Раковины"),
        ("смесител", "Смесители"), ("духовой шкаф", "Духовые шкафы"),
        ("газовая панел", "Газовые панели"), ("водонагреват", "Водонагреватели"),
        ("накопительный", "Водонагреватели"), ("проточный", "Водонагреватели"),
        ("чайник", "Чайники и термопоты"), ("термопот", "Чайники и термопоты"),
        ("блендер", "Блендеры и кухонные процессоры"), ("процессор", "Блендеры и кухонные процессоры"),
        ("мясорубк", "Мясорубки"), ("фен", "Фены и стайлеры"),
        ("утюг", "Утюги"), ("увлажнител", "Увлажнители воздуха"),
        ("вентилятор", "Вентиляторы"), ("конвектор", "Обогреватели и конвекторы"),
        ("радиатор", "Обогреватели и конвекторы"), ("обогреват", "Обогреватели и конвекторы"),
        ("пылесос", "Пылесосы"), ("весы", "Весы"), ("тостер", "Тостеры и вафельницы"),
        ("аэрогрил", "Аэрогрили"), ("соковыжималк", "Соковыжималки"),
    ]
    for k, v in rules:
        if k in n: return v
    return "Мелкая бытовая техника"

def get_user():
    uid = session.get("user_id")
    return db.session.get(User, uid) if uid else None

def get_guest_token():
    if "guest_token" not in session:
        session["guest_token"] = uuid.uuid4().hex
        session.permanent = True
    return session["guest_token"]

def is_product_in_group(p, group_slug):
    n = (p.name or "").lower()
    cat = (p.category.name or "").lower() if p.category else ""
    text = n + " " + cat
    if group_slug == "all": return True
    if group_slug == "plumbing" and any(k in text for k in PLUMBING_BLACKLIST): return False
    if group_slug == "large": return any(k in text for k in LARGE_KEYWORDS)
    if group_slug == "small": return any(k in text for k in SMALL_KEYWORDS)
    if group_slug == "gifts_women": return any(k in text for k in WOMEN_KEYWORDS)
    if group_slug == "gifts_men": return any(k in text for k in MEN_KEYWORDS)
    for g in GROUPS:
        if g["slug"] == group_slug:
            if not g["sub"]: return True
            return any(any(k in text for k in kws) for _, _, kws in g["sub"])
    return True

def is_product_in_sub(p, sub_slug):
    n = (p.name or "").lower()
    cat = (p.category.name or "").lower() if p.category else ""
    text = n + " " + cat
    for g in GROUPS:
        for s_slug, _, kws in g["sub"]:
            if s_slug == sub_slug: return any(k in text for k in kws)
    return True

def get_ratings_map():
    rows = Review.query.filter(Review.status == "approved").all()
    res = {}
    for r in rows:
        d = res.setdefault(r.product_id, [0, 0])
        d[0] += int(r.rating or 0)
        d[1] += 1
    return {pid: {"avg": round(s / c, 1) if c else 0.0, "count": c} for pid, (s, c) in res.items()}

def relevance_score(p, rating_info=None):
    text = (p.name or "").lower()
    score = 0
    for kw, w in RELEVANCE_WEIGHTS:
        if kw in text:
            score += w
            break
    score += 25 if (p.quantity or 0) > 0 else -50
    dp = p.discount_percent or 0
    if dp > 0: score += min(dp, 40)
    if rating_info and rating_info.get("count"): score += rating_info["avg"] * 3
    return score + (p.id or 0) * 0.001

def get_fav_ids():
    u = get_user()
    rows = Favorite.query.filter_by(user_id=u.id).all() if u else Favorite.query.filter_by(guest_token=get_guest_token()).all()
    return {r.product_id for r in rows}

def get_cart_items():
    u = get_user()
    return CartItem.query.filter_by(user_id=u.id).all() if u else CartItem.query.filter_by(guest_token=get_guest_token()).all()


def cart_totals(items=None):
    items = get_cart_items() if items is None else items
    total = round(sum((i.product.price or 0) * int(i.qty or 1) for i in items if i.product), 2)
    # «Было» — по минимальной рыночной цене, только для товаров, где она известна.
    old = 0.0
    for i in items:
        if not i.product: continue
        old += (i.product.best_marketplace_price or i.product.price or 0) * int(i.qty or 1)
    return {"total": total, "old_total": round(old, 2), "savings": max(0, round(old - total)), "count": sum(int(i.qty or 1) for i in items if i.product)}


def record_product_view(pid):
    """Запомнить товар в истории просмотров (для профиля и раздела бонусов)."""
    try:
        u = get_user()
        if u:
            row = ProductView.query.filter_by(user_id=u.id, product_id=pid).order_by(ProductView.id.desc()).first()
            if row:
                row.viewed_at = datetime.utcnow()
            else:
                db.session.add(ProductView(user_id=u.id, product_id=pid, viewed_at=datetime.utcnow()))
        else:
            row = ProductView.query.filter_by(guest_token=get_guest_token(), product_id=pid).order_by(ProductView.id.desc()).first()
            if row:
                row.viewed_at = datetime.utcnow()
            else:
                db.session.add(ProductView(guest_token=get_guest_token(), product_id=pid, viewed_at=datetime.utcnow()))
        db.session.commit()
    except Exception:
        db.session.rollback()


def get_recently_viewed(limit=8):
    u = get_user()
    if u:
        rows = ProductView.query.filter(ProductView.user_id == u.id, ProductView.product_id.isnot(None)).order_by(ProductView.viewed_at.desc(), ProductView.id.desc()).limit(80).all()
    else:
        token = session.get("guest_token")
        if not token:
            return []
        rows = ProductView.query.filter(ProductView.guest_token == token, ProductView.product_id.isnot(None)).order_by(ProductView.viewed_at.desc(), ProductView.id.desc()).limit(80).all()
    seen, out = set(), []
    for r in rows:
        if r.product and r.product.id not in seen:
            seen.add(r.product.id); out.append(r.product)
            if len(out) >= limit: break
    return out


def get_recommendations(limit=8):
    """Подобрать похожие по категории/бренду товары на основе истории и избранного."""
    seen = {p.id for p in get_recently_viewed(20)} | set(get_fav_ids()) | {i.product_id for i in get_cart_items()}
    seeds = [db.session.get(Product, pid) for pid in seen]
    seeds = [p for p in seeds if p]
    if not seeds:
        rated = get_ratings_map()
        return sorted(Product.query.all(), key=lambda p: relevance_score(p, rated.get(p.id)), reverse=True)[:limit]
    cats = {p.category_id for p in seeds if p.category_id}
    brands = {(p.brand or "").lower() for p in seeds if p.brand}
    rated = get_ratings_map()
    candidates = Product.query.filter(~Product.id.in_(list(seen) or [-1])).all()
    def score(p):
        s = 0.0
        if p.category_id in cats: s += 8
        if p.brand and p.brand.lower() in brands: s += 4
        return s + relevance_score(p, rated.get(p.id)) * 0.03
    return sorted(candidates, key=score, reverse=True)[:limit]


def avatar_url_for(user):
    if not user or not getattr(user, "avatar", None):
        return ""
    path = os.path.join(AVATAR_DIR, os.path.basename(user.avatar))
    if not os.path.isfile(path):
        return ""
    return url_for("static", filename="uploads/avatars/" + os.path.basename(user.avatar))


def merge_guest_data(user):
    """Перенести избранное, корзину и историю просмотров гостя в созданный/входной аккаунт."""
    gt = session.get("guest_token")
    if not gt or not user:
        return
    for f in Favorite.query.filter_by(guest_token=gt).all():
        if not Favorite.query.filter_by(user_id=user.id, product_id=f.product_id).first():
            f.user_id = user.id; f.guest_token = None
    for c in CartItem.query.filter_by(guest_token=gt).all():
        if not CartItem.query.filter_by(user_id=user.id, product_id=c.product_id).first():
            c.user_id = user.id; c.guest_token = None
    for v in ProductView.query.filter_by(guest_token=gt).all():
        old = ProductView.query.filter_by(user_id=user.id, product_id=v.product_id).first()
        if old:
            if v.viewed_at and (not old.viewed_at or v.viewed_at > old.viewed_at):
                old.viewed_at = v.viewed_at
            db.session.delete(v)
        else:
            v.user_id = user.id; v.guest_token = None
    db.session.commit()


def subcategory_tiles_for_group(group_slug, products=None):
    """Квадратные плитки подкатегорий: реальные категории товаров внутри выбранной группы."""
    if not group_slug:
        return []
    products = Product.query.all() if products is None else products
    cats = {}
    for p in products:
        if not p.category or not is_product_in_group(p, group_slug):
            continue
        cid = p.category.id
        row = cats.setdefault(cid, {"id": cid, "slug": p.category.slug, "name": p.category.name, "count": 0, "image": ""})
        row["count"] += 1
        if not row["image"] and p.images:
            row["image"] = p.images[0]
    return sorted(cats.values(), key=lambda x: (-x["count"], x["name"]))


def get_popular_queries(limit=6):
    """Популярные текстовые запросы за 30 дней + начальный набор, пока статистики мало."""
    since = datetime.utcnow() - timedelta(days=30)
    rows = SearchEvent.query.filter(SearchEvent.mode == "text", SearchEvent.created_at >= since, SearchEvent.query_norm != "").all()
    counts, display = Counter(), {}
    for r in rows:
        key = r.query_norm or smart_search.norm_text(r.query_text)
        if len(key) < 2: continue
        counts[key] += 1
        display.setdefault(key, (r.query_text or key).strip().lower())
    out = [display[k] for k, _ in counts.most_common(limit)]
    for default in smart_search.DEFAULT_POPULAR:
        if len(out) >= limit: break
        if default not in out: out.append(default)
    return out[:limit]


def get_user_search_history(user, limit=10):
    if not user:
        return []
    rows = SearchHistory.query.filter_by(user_id=user.id).order_by(SearchHistory.created_at.desc(), SearchHistory.id.desc()).limit(limit).all()
    out, seen = [], set()
    for r in rows:
        key = r.query_norm or smart_search.norm_text(r.query_text)
        text = (r.query_text or key).strip()
        if len(text) < 2 or key in seen: continue
        seen.add(key); out.append(text)
        if len(out) >= limit: break
    return out


def record_text_search(query, total, shown_ids=None):
    """Сохранить текст. поиск. Повтор того же запроса в течение 30 минут обновляет запись, а не раздувает статистику."""
    text = (query or "").strip()[:300]
    key = smart_search.norm_text(text)[:300]
    if len(key) < 2: return None
    try:
        u = get_user(); gt = get_guest_token(); now = datetime.utcnow()
        recent_q = SearchEvent.query.filter_by(mode="text", query_norm=key)
        recent_q = recent_q.filter_by(user_id=u.id) if u else recent_q.filter_by(guest_token=gt)
        recent = recent_q.order_by(SearchEvent.created_at.desc()).first()
        if recent and recent.created_at and (now - recent.created_at) < timedelta(minutes=30):
            recent.query_text = text; recent.found = total > 0; recent.result_count = total
            recent.exact_count = total; recent.shown_product_ids = shown_ids or []; recent.created_at = now
            event = recent
        else:
            event = SearchEvent(query_text=text, query_norm=key, mode="text", user_id=u.id if u else None,
                                guest_token=gt, found=total > 0, result_count=total, exact_count=total,
                                shown_product_ids=shown_ids or [], created_at=now)
            db.session.add(event)
        if u:
            h = SearchHistory.query.filter_by(user_id=u.id, query_norm=key).first()
            if h:
                h.query_text = text; h.created_at = now
            else:
                db.session.add(SearchHistory(user_id=u.id, query_text=text, query_norm=key, created_at=now))
            # личная история — последние 30 уникальных запросов
            old_rows = SearchHistory.query.filter_by(user_id=u.id).order_by(SearchHistory.created_at.desc()).offset(30).all()
            for old in old_rows: db.session.delete(old)
        db.session.commit(); return event
    except Exception:
        db.session.rollback(); return None


def record_photo_search(analysis, main_product, shown_ids, exact_count, thumb_bytes):
    """Сохранить фото-поиск для админского спроса, даже если товар не найден."""
    try:
        u = get_user(); gt = get_guest_token()
        if exact_count and main_product:
            title = main_product.name
        else:
            title = analysis.get("recognized_title") or ""
            if not title and analysis.get("predicted_category_name"):
                title = "Поиск по фото: " + analysis["predicted_category_name"] + " (точный товар не найден)"
        title = title[:320]
        event = SearchEvent(
            query_text=(analysis.get("ocr_text") or "Поиск по фотографии")[:4000],
            query_norm=(smart_search.norm_text(analysis.get("ocr_text") or "") or "")[:300],
            mode="photo", user_id=u.id if u else None, guest_token=gt,
            recognized_title=title, brand=((main_product.brand if (main_product and exact_count) else analysis.get("brand")) or "")[:120],
            model=(analysis.get("model") or "")[:120], category_id=analysis.get("predicted_category_id"),
            category_name=(analysis.get("predicted_category_name") or "")[:160], found=bool(exact_count),
            exact_count=int(exact_count or 0), result_count=len(shown_ids or []), shown_product_ids=shown_ids or [],
            ocr_text=(analysis.get("ocr_text") or "")[:8000], thumbnail=thumb_bytes, created_at=datetime.utcnow(),
        )
        db.session.add(event); db.session.commit(); return event
    except Exception:
        db.session.rollback(); return None


def send_telegram(text, reply_markup=None):
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id: return False
    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as r: return r.status == 200
    except Exception: return False

def send_max(text, attachments=None):
    """Отправить уведомление в личный диалог MAX через официального бота."""
    token = os.environ.get("MAX_BOT_TOKEN", "").strip()
    user_id = os.environ.get("MAX_USER_ID", "").strip()
    if not token or not user_id: return False
    try:
        api_base = os.environ.get("MAX_API_BASE", "https://platform-api2.max.ru").rstrip("/")
        url = api_base + "/messages?" + urllib.parse.urlencode({"user_id": user_id})
        payload = {"text": str(text or "")[:4000], "notify": True}
        if attachments:
            payload["attachments"] = attachments
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Authorization": token, "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as r: return r.status == 200
    except Exception as e:
        print("MAX notify error:", repr(e), flush=True)
        return False


# ---------- Почта, восстановление пароля, смена пароля и Google OAuth ----------
PASSWORD_MIN_LENGTH = 6

def mail_is_configured():
    return bool((os.environ.get("SMTP_HOST") or "").strip() or (os.environ.get("RESEND_API_KEY") or "").strip())


def send_email(to_email, subject, body):
    """Отправка transactional-письма через Resend API или обычный SMTP.

    SMTP_HOST/SMTP_PORT/SMTP_USER/SMTP_PASSWORD/SMTP_FROM (SSL 465 по умолчанию;
    для STARTTLS обычно SMTP_PORT=587). Альтернатива — RESEND_API_KEY и MAIL_FROM.
    Неудачная отправка не раскрывает пользователю наличие аккаунта.
    """
    to_email = (to_email or "").strip()
    if not to_email or not mail_is_configured():
        return False
    sender = (os.environ.get("MAIL_FROM") or os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER") or "").strip()
    try:
        resend_key = (os.environ.get("RESEND_API_KEY") or "").strip()
        if resend_key:
            if not sender:
                return False
            rr = requests.post("https://api.resend.com/emails", timeout=15,
                               headers={"Authorization": "Bearer " + resend_key, "Content-Type": "application/json"},
                               json={"from": sender, "to": [to_email], "subject": subject, "text": body})
            if rr.status_code not in (200, 201):
                print("Email send error (Resend):", rr.status_code, flush=True)
                return False
            return True
        host = (os.environ.get("SMTP_HOST") or "").strip()
        port = int(os.environ.get("SMTP_PORT") or 465)
        user = (os.environ.get("SMTP_USER") or "").strip()
        password = os.environ.get("SMTP_PASSWORD") or ""
        if not host or not sender:
            return False
        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.set_content(body)
        use_ssl = (os.environ.get("SMTP_SSL") or "").strip().lower() not in ("0", "false", "no")
        if port == 587 and not os.environ.get("SMTP_SSL"):
            use_ssl = False
        smtp = smtplib.SMTP_SSL(host, port, timeout=18) if use_ssl else smtplib.SMTP(host, port, timeout=18)
        try:
            smtp.ehlo()
            if not use_ssl and (os.environ.get("SMTP_TLS") or "1").strip().lower() not in ("0", "false", "no"):
                smtp.starttls(); smtp.ehlo()
            if user:
                smtp.login(user, password)
            smtp.send_message(msg)
        finally:
            try: smtp.quit()
            except Exception: pass
        return True
    except Exception as exc:
        print("Email send error:", type(exc).__name__, str(exc)[:180], flush=True)
        return False


def password_reset_hash(raw_token):
    return hashlib.sha256((raw_token or "").encode("utf-8")).hexdigest()


def public_link(path):
    base = (os.environ.get("PUBLIC_BASE_URL") or request.url_root or "").rstrip("/")
    return base + "/" + str(path).lstrip("/")


def password_reset_user(raw_token):
    if not raw_token or len(raw_token) < 24:
        return None
    tok = PasswordResetToken.query.filter_by(token_hash=password_reset_hash(raw_token)).first()
    if not tok or tok.used_at or not tok.expires_at or tok.expires_at < datetime.utcnow():
        return None
    u = db.session.get(User, tok.user_id)
    if not u or not u.is_active:
        return None
    return u


def google_oauth_ready():
    return bool((os.environ.get("GOOGLE_CLIENT_ID") or "").strip() and (os.environ.get("GOOGLE_CLIENT_SECRET") or "").strip())


def safe_next_url(value):
    value = (value or "").strip()
    if value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value
    return "/account"


def merge_email_user_into_session(u, next_url=None):
    session["user_id"] = u.id
    session.permanent = True
    merge_guest_data(u)
    return redirect(safe_next_url(next_url) if next_url else url_for("index"))


def normalize_phone_digits(phone):
    digits = re.sub(r"\D", "", str(phone or ""))
    if digits.startswith("8") and len(digits) == 11:
        digits = "7" + digits[1:]
    if len(digits) == 10:
        digits = "7" + digits
    return digits

def format_money_rub(value):
    return f"{int(round(float(value or 0))):,}".replace(",", " ") + " руб."

def format_phone_pretty(phone):
    digits = normalize_phone_digits(phone)
    if len(digits) == 11:
        return f"+{digits[0]} {digits[1:4]} {digits[4:7]}-{digits[7:9]}-{digits[9:11]}"
    return str(phone or "")

def build_contact_links(name, phone):
    """Текст и inline-кнопки для связи с покупателем из уведомления."""
    digits = normalize_phone_digits(phone)
    if not digits:
        return None, "", ""
    greeting = urllib.parse.quote(f"Здравствуйте, {name}! Это магазин «Уценка Плюс» по поводу вашего заказа на сайте.", safe="")
    wa_url = f"https://wa.me/{digits}?text={greeting}"
    tg_url = f"https://t.me/+{digits}"
    max_url = "https://max.ru/"
    markup = {"inline_keyboard": [[
        {"text": "💬 WhatsApp", "url": wa_url},
        {"text": "✈️ Telegram", "url": tg_url},
        {"text": "🟣 MAX", "url": max_url},
    ]]}
    html_links = (
        "<b>Связаться с покупателем:</b>\n"
        f'<a href="{html.escape(wa_url, quote=True)}">💬 WhatsApp</a> · '
        f'<a href="{html.escape(tg_url, quote=True)}">✈️ Telegram</a> · '
        f'<a href="{max_url}">🟣 MAX</a>\n'
        f"MAX: откройте приложение и найдите чат по номеру +{digits}."
    )
    plain_links = (
        "Связаться с покупателем:\n"
        f"WhatsApp: {wa_url}\n"
        f"Telegram: {tg_url}\n"
        f"MAX: {max_url}\n"
        f"В MAX откройте приложение и найдите чат по номеру +{digits}."
    )
    return markup, html_links, plain_links

def build_max_attachments(markup):
    """Преобразовать Telegram inline-кнопки в MAX inline_keyboard."""
    rows = (markup or {}).get("inline_keyboard") or []
    buttons = []
    for row in rows:
        row_buttons = [{"type": "link", "text": btn.get("text", ""), "url": btn["url"]} for btn in row if btn.get("url")]
        if row_buttons:
            buttons.append(row_buttons)
    return [{"type": "inline_keyboard", "payload": {"buttons": buttons}}] if buttons else None

def build_lead_notification(lead, prod=None):
    name = html.escape(str(lead.name or ""))
    digits = normalize_phone_digits(lead.phone)
    phone_text = html.escape(format_phone_pretty(lead.phone))
    phone_html = f'<a href="tel:+{digits}">{phone_text}</a>' if digits else phone_text
    html_lines = ["<b>🛒 НОВАЯ ЗАЯВКА С САЙТА «Уценка Плюс»</b>", f"Имя: <b>{name}</b>", f"Телефон: {phone_html}"]
    plain_lines = ["🛒 НОВАЯ ЗАЯВКА С САЙТА «Уценка Плюс»", f"Имя: {lead.name or ''}", f"Телефон: {format_phone_pretty(lead.phone)}"]
    if prod:
        prod_name = html.escape(str(prod.name or ""))
        price = format_money_rub(prod.price)
        html_lines.append(f"Товар: <b>{prod_name}</b> — {price}")
        plain_lines.append(f"Товар: {prod.name} — {price}")
    comment = (lead.comment or "").strip()
    if comment:
        html_lines.append(f"Комментарий: {html.escape(comment)}")
        plain_lines.append(f"Комментарий: {comment}")
    markup, html_contacts, plain_contacts = build_contact_links(lead.name, lead.phone)
    if markup:
        html_lines += ["", html_contacts]
        plain_lines += ["", plain_contacts]
    return "\n".join(html_lines), "\n".join(plain_lines), markup

def build_order_notification(order, item_rows):
    name = html.escape(str(order.customer_name or ""))
    digits = normalize_phone_digits(order.phone)
    phone_text = html.escape(format_phone_pretty(order.phone))
    phone_html = f'<a href="tel:+{digits}">{phone_text}</a>' if digits else phone_text
    html_lines = [
        "<b>🛒 НОВЫЙ ЗАКАЗ С САЙТА «Уценка Плюс»</b>",
        f"Заказ №{order.id}",
        f"Имя: <b>{name}</b>",
        f"Телефон: {phone_html}",
        "",
        "<b>Состав заказа:</b>",
    ]
    plain_lines = ["🛒 НОВЫЙ ЗАКАЗ С САЙТА «Уценка Плюс»", f"Заказ №{order.id}", f"Имя: {order.customer_name or ''}", f"Телефон: {format_phone_pretty(order.phone)}", "", "Состав заказа:"]
    for n, row in enumerate(item_rows, 1):
        line_total = float(row["price"] or 0) * row["qty"]
        html_lines.append(f"{n}. {html.escape(str(row['name'] or ''))} — {row['qty']} шт. × {format_money_rub(row['price'])} = <b>{format_money_rub(line_total)}</b>")
        plain_lines.append(f"{n}. {row['name']} — {row['qty']} шт. × {format_money_rub(row['price'])} = {format_money_rub(line_total)}")
    total_text = format_money_rub(order.total_amount)
    html_lines += ["", f"<b>Итого: {total_text}</b>"]
    plain_lines += ["", f"Итого: {total_text}"]
    if order.comment:
        html_lines.append(f"Комментарий: {html.escape(order.comment)}")
        plain_lines.append(f"Комментарий: {order.comment}")
    delivery = {"pickup": "Самовывоз", "delivery": "Доставка по Ставрополю"}.get(order.delivery_method, order.delivery_method or "")
    if delivery:
        html_lines.append(f"Получение: {html.escape(str(delivery))}")
        plain_lines.append(f"Получение: {delivery}")
    markup, html_contacts, plain_contacts = build_contact_links(order.customer_name, order.phone)
    if markup:
        html_lines += ["", html_contacts]
        plain_lines += ["", plain_contacts]
    return "\n".join(html_lines), "\n".join(plain_lines), markup

def get_db_path():
    uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
    return uri[len("sqlite:///"):] if uri.startswith("sqlite:///") else os.path.join(os.path.dirname(__file__), "ucenka.db")


_db_init_lock = __import__("threading").Lock()

def ensure_database_ready():
    """Создать таблицы и один раз наполнить постоянную PostgreSQL каталогом.

    Исходные 456 товаров, категории и стартовые заявки читаются из приложенного
    к образу SQLite только для чтения. Все последующие аккаунты/заказы/поиски
    на Layero пишутся уже в постоянную базу и переживают сборки и перезапуски.
    """
    if getattr(app, "_db_ready", False):
        return
    with _db_init_lock:
        if getattr(app, "_db_ready", False):
            return
        db.create_all()
        if app.config.get("DATABASE_BACKEND") == "postgresql" and Product.query.count() == 0:
            source = os.path.join(app.root_path, "ucenka.db")
            if not os.path.isfile(source):
                raise RuntimeError("Не найден исходный каталог ucenka.db для первичного наполнения PostgreSQL")
            src = sqlite3.connect("file:" + source + "?mode=ro", uri=True)
            src.row_factory = sqlite3.Row
            try:
                existing = {r[0] for r in src.execute("select name from sqlite_master where type='table'")}
                with db.engine.begin() as conn:
                    for table in db.metadata.sorted_tables:
                        if table.name not in existing:
                            continue
                        rows = src.execute('SELECT * FROM "' + table.name + '"').fetchall()
                        if not rows:
                            continue
                        payload = []
                        for row in rows:
                            values = {}
                            for col in table.columns:
                                if col.name not in row.keys():
                                    continue
                                val = row[col.name]
                                if val is not None:
                                    if isinstance(col.type, JSON) and isinstance(val, (str, bytes)):
                                        val = json.loads(val)
                                    elif isinstance(col.type, DateTime) and isinstance(val, str):
                                        val = datetime.fromisoformat(val)
                                    elif isinstance(col.type, Boolean) and isinstance(val, int):
                                        val = bool(val)
                                values[col.name] = val
                            payload.append(values)
                        conn.execute(table.insert(), payload)
                        if "id" in table.c:
                            conn.execute(text(
                                'SELECT setval(pg_get_serial_sequence(:t, :c), (SELECT COALESCE(MAX(id), 1) FROM "' + table.name + '"))'
                            ), {"t": table.name, "c": "id"})
            finally:
                src.close()
        app._db_ready = True


def check_admin():
    auth = request.authorization
    return bool(auth and auth.username == "admin" and auth.password == os.environ.get("ADMIN_PASS", "change-me"))



def _calc_group_icons():
    if "_cached_group_icons" in app.config:
        return app.config["_cached_group_icons"], app.config["_cached_sub_icons"]
    prods = Product.query.all()
    gi, si = {}, {}
    for g in GROUPS:
        gi[g["slug"]] = None
        for p in prods:
            if p.images and len(p.images) > 0 and is_product_in_group(p, g["slug"]):
                gi[g["slug"]] = p.images[0]
                break
    for g in GROUPS:
        for s_slug, _, _ in g["sub"]:
            si[s_slug] = None
            for p in prods:
                if p.images and len(p.images) > 0 and is_product_in_sub(p, s_slug):
                    si[s_slug] = p.images[0]
                    break
    app.config["_cached_group_icons"] = gi
    app.config["_cached_sub_icons"] = si
    return gi, si

@app.context_processor
def inject_globals():
    return {
        "ADDRESS": "г. Ставрополь, ул. 50 лет ВЛКСМ, 16/6, цокольный этаж",
        "PHONE": "+7 934 010-77-70", "PHONE_RAW": "+79340107770",
        "HOURS": "Ежедневно 10:00–20:00", "STORE": "Уценка Плюс",
        "SLOGAN": "Сэкономь на коробке — потрать с пользой!",
        "GROUPS": GROUPS, "group_icons": _calc_group_icons()[0], "sub_icons": _calc_group_icons()[1], "current_user": get_user(),
        "avatar_url": avatar_url_for(get_user()),
        "format_phone_pretty": format_phone_pretty,
        "fav_count": len(get_fav_ids()), "cart_count": sum((c.qty or 1) for c in get_cart_items()),
    }

@app.route("/")
def index():
    products = Product.query.all()
    ratings = get_ratings_map()
    products.sort(key=lambda p: relevance_score(p, ratings.get(p.id)), reverse=True)
    promos = NewsPromo.query.filter_by(is_active=True).order_by(NewsPromo.id.desc()).limit(4).all()
    banners = []
    for pr in promos:
        banners.append({"eyebrow": "Новости и акции", "title": pr.title, "text": pr.text, "link": "/news", "action": "Подробнее", "theme": "violet"})
    banners += [
        {"eyebrow": "Уценённая техника", "title": "Цены ниже Ozon и Wildberries на 15–30%", "text": "Проверенная техника с небольшими дефектами. Оплата при получении и проверке.", "link": "/catalog?sort=discount", "action": "Смотреть скидки", "theme": "orange"},
        {"eyebrow": "Гарантия лучшей цены", "title": "Нашли дешевле? Отнимем ещё 10%", "text": "Покажите ссылку на товар в наличии до покупки. Скидка — не более −30% от рыночной цены.", "link": "/warranty", "action": "Условия гарантии", "theme": "dark"},
        {"eyebrow": "Доставка и оплата", "title": "Бесплатная доставка по Ставрополю", "text": "Крупногабаритную технику привезём до двери. Проверьте товар до оплаты.", "link": "/contacts", "action": "Как получить заказ", "theme": "green"},
    ]
    if not get_user():
        banners.append({
            "eyebrow": "Клуб «Уценка Плюс»", "title": "Зарегистрируйся, чтобы получать промокоды, новости об акциях и скидках",
            "text": "Личный кабинет, любимые товары, история заказов и персональные предложения — в одном месте.",
            "link": "/register", "action": "Зарегистрироваться", "theme": "registration", "kind": "registration",
            "secondary_link": "/login", "secondary_label": "У меня уже есть аккаунт",
        })
    return render_template("index.html", products=products, ratings=ratings, promos=promos, banners=banners)


@app.route("/api/health")
def api_health():
    """Публичные флаги готовности без значений секретов и персональных данных."""
    backend = app.config.get("DATABASE_BACKEND", "sqlite")
    db_ok = True
    try:
        db.session.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return jsonify({"ok": bool(db_ok), "database": backend, "persistent": backend == "postgresql" and db_ok,
                    "mail_configured": mail_is_configured(), "google_configured": google_oauth_ready(),
                    "photo_ai": "dinov2-small-int8 + rapidocr", "workers": 1}), (200 if db_ok else 503)


@app.route("/catalog")
def catalog():
    q = request.args.get("q", "").strip()
    cat = request.args.get("category", "")
    group = request.args.get("group", "")
    sub = request.args.get("sub", "")
    brand = request.args.get("brand", "")
    price_min = request.args.get("price_min", type=float)
    price_max = request.args.get("price_max", type=float)
    sort = request.args.get("sort", "relevance")
    query = Product.query
    if cat: query = query.join(Category).filter(Category.slug == cat)
    if brand: query = query.filter(Product.brand == brand)
    if price_min is not None: query = query.filter(Product.price >= price_min)
    if price_max is not None: query = query.filter(Product.price <= price_max)
    products = query.all()
    if group: products = [p for p in products if is_product_in_group(p, group)]
    if sub: products = [p for p in products if is_product_in_sub(p, sub)]
    if q:
        products = [p for p in products if search_matches(q, p.name, p.brand, p.category.name if p.category else "")]
    ratings = get_ratings_map()
    if sort == "price_asc": products.sort(key=lambda p: p.price)
    elif sort == "price_desc": products.sort(key=lambda p: -p.price)
    elif sort == "discount": products.sort(key=lambda p: p.discount_percent or 0, reverse=True)
    else: products.sort(key=lambda p: relevance_score(p, ratings.get(p.id)), reverse=True)
    active_group = next((g for g in GROUPS if g["slug"] == group), None)
    subcategory_tiles = subcategory_tiles_for_group(group) if active_group and group != "electronics" else []
    return render_template("catalog.html", products=products, categories=Category.query.order_by(Category.name).all(),
        brands=sorted({b[0] for b in db.session.query(Product.brand).distinct().all() if b[0]}),
        ratings=ratings, active_group=active_group, active_sub=sub, sub_list=active_group["sub"] if active_group else [],
        subcategory_tiles=subcategory_tiles,
        filters={"q": q, "category": cat, "group": group, "sub": sub, "brand": brand, "price_min": price_min or "", "price_max": price_max or "", "sort": sort})

def _public_product_characteristics(characteristics):
    """Убрать из витрины внутренние закупочные данные; в админке они остаются."""
    if not isinstance(characteristics, dict):
        return {}
    private_markers = (
        "цена партн", "рыночная цена", "минимальная цена", "мин. цена",
        "нижняя граница", "партия",
    )
    result = {}
    for key, value in characteristics.items():
        normalized = str(key).strip().lower().replace("ё", "е")
        if any(marker in normalized for marker in private_markers):
            continue
        result[key] = value
    return result


@app.route("/product/<int:pid>")
def product(pid):
    p = Product.query.get_or_404(pid)
    record_product_view(p.id)
    ratings = get_ratings_map()
    similar = Product.query.filter(Product.category_id == p.category_id, Product.id != p.id).limit(8).all()
    reviews = Review.query.filter_by(product_id=p.id, status="approved").order_by(Review.id.desc()).all()
    questions = Question.query.filter_by(product_id=p.id, status="approved").order_by(Question.id.desc()).all()
    return render_template("product.html", product=p, public_characteristics=_public_product_characteristics(p.characteristics), similar=similar, ratings=ratings, reviews=reviews, questions=questions, in_fav=(p.id in get_fav_ids()))

@app.route("/favorites")
def favorites_page():
    fav_ids = get_fav_ids()
    products = Product.query.filter(Product.id.in_(list(fav_ids))).all() if fav_ids else []
    return render_template("favorites.html", products=products, ratings=get_ratings_map())

@app.route("/cart")
def cart_page():
    items = get_cart_items()
    totals = cart_totals(items)
    return render_template("cart.html", items=items, total=totals["total"], old_total=totals["old_total"], savings=totals["savings"], count=totals["count"])

@app.route("/news")
def news_page():
    return render_template("news.html", promos=NewsPromo.query.filter_by(is_active=True).order_by(NewsPromo.id.desc()).all())


@app.route("/search")
def search_hub():
    """Живой поиск: история, популярные запросы и иконки категорий."""
    return render_template("search.html", popular=get_popular_queries(),
                           search_history=get_user_search_history(get_user()))


@app.route("/photo-search", methods=["GET", "POST"])
def photo_search_page():
    """Умный поиск: OCR текста + CLIP-визуал, только та же категория аналогов. Файл на диск не сохраняем."""
    if request.method == "GET":
        return render_template("photo_search.html", preview="", error="", analysis=None, exact_results=[], similar_results=[], related_categories=[])
    f = request.files.get("photo")
    if not f or not f.filename:
        flash("Выберите фотографию товара", "err")
        return redirect(url_for("search_hub"))
    try:
        data = f.read()
        if not data:
            raise ValueError("Пустой файл")
        if len(data) > app.config.get("MAX_CONTENT_LENGTH", 8 * 1024 * 1024):
            raise ValueError("Файл больше 8 МБ")
        img = Image.open(io.BytesIO(data)); img.load()
        thumb_bytes, preview = smart_search.thumbnail(img)
        # Только один фото-поиск одновременно: затем модели освобождаются, чтобы
        # процесс не превышал лимит памяти Layero Free. Обычные страницы работают
        # параллельно во втором потоке gunicorn.
        with smart_search._search_lock:
            try:
                analysis = smart_search.search_image(data, db_path=get_db_path(), limit=24)
            finally:
                smart_search.release_models()
        exact_ids = [int(x["product_id"]) for x in analysis.get("exact", [])]
        similar_ids = [int(x["product_id"]) for x in analysis.get("similar", [])]
        all_ids = list(dict.fromkeys(exact_ids + similar_ids))
        products = {p.id: p for p in Product.query.filter(Product.id.in_(all_ids)).all()} if all_ids else {}
        exact_results = []
        for h in analysis.get("exact", []):
            p = products.get(int(h["product_id"]))
            if p: exact_results.append({"product": p, "score": h.get("score", 100), "method": h.get("method", "")})
        similar_results = []
        for h in analysis.get("similar", []):
            p = products.get(int(h["product_id"]))
            if p: similar_results.append({"product": p, "score": round(float(h.get("score", 0)) * 100, 1)})
        shown_ids = exact_ids + similar_ids
        main_product = exact_results[0]["product"] if exact_results else (similar_results[0]["product"] if similar_results else None)
        record_photo_search(analysis, main_product, shown_ids, len(exact_results), thumb_bytes)
        # Связанные категории для случая, когда аналогов в искомой категории нет.
        related_categories = []
        for name in analysis.get("related_category_names", []):
            c = Category.query.filter_by(name=name).first()
            if c: related_categories.append(c)
        return render_template("photo_search.html", preview=preview, error="", analysis=analysis,
                               exact_results=exact_results, similar_results=similar_results,
                               related_categories=related_categories)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        flash("Не удалось распознать изображение. Загрузите JPG, PNG или WEBP до 8 МБ.", "err")
        return render_template("photo_search.html", preview="", error=str(exc), analysis=None, exact_results=[], similar_results=[], related_categories=[])
    except Exception:
        flash("Не удалось обработать фото. Попробуйте другое изображение.", "err")
        return render_template("photo_search.html", preview="", error="Ошибка обработки", analysis=None, exact_results=[], similar_results=[], related_categories=[])


@app.route("/api/search/live")
def api_search_live():
    """Живые результаты с 2 букв + подсказки только «названия товаров» и «бренды»."""
    q = (request.args.get("q") or "").strip()
    result = smart_search.live_text_search(q, smart_search.get_catalog(get_db_path()), limit=24)
    ids = [int(x) for x in result["product_ids"]]
    by_id = {p.id: p for p in Product.query.filter(Product.id.in_(ids)).all()} if ids else {}
    ordered = [by_id[i] for i in ids if i in by_id]
    html_out = render_template("_live_results.html", products=ordered, ratings=get_ratings_map(), total=result["total"], query=q) if len(smart_search.norm_text(q)) >= 2 else ""
    return jsonify({"ok": True, "query": q, "total": result["total"], "shown": len(ordered), "product_ids": ids,
                    "suggestions": result["suggestions"], "html": html_out,
                    "catalog_url": "/catalog?" + urllib.parse.urlencode({"q": q})})


@app.route("/api/search/record", methods=["POST"])
def api_search_record():
    """Записать итоговый текстовый запрос после паузы в вода — для истории, популярных и спроса."""
    data = request.get_json(silent=True) or {}
    q = (data.get("q") or "").strip()
    if len(smart_search.norm_text(q)) < 2:
        return jsonify({"ok": False}), 400
    result = smart_search.live_text_search(q, smart_search.get_catalog(get_db_path()), limit=24)
    record_text_search(q, result["total"], result["product_ids"])
    return jsonify({"ok": True, "total": result["total"]})


@app.route("/api/search/history/clear", methods=["POST"])
def api_search_history_clear():
    u = get_user()
    if u:
        SearchHistory.query.filter_by(user_id=u.id).delete(synchronize_session=False)
        db.session.commit()
    return jsonify({"ok": True})


@app.route("/contacts")
def contacts(): return render_template("contacts.html")

@app.route("/warranty")
def warranty_page(): return render_template("warranty.html")

@app.route("/login", methods=["GET", "POST"])
def login_page():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        phone = re.sub(r"\D", "", request.form.get("phone") or "")
        pwd = request.form.get("password") or ""
        u = User.query.filter_by(email=email).first() if email else (User.query.filter_by(phone=phone).first() if phone else None)
        if u and u.is_active and u.password_hash and check_password_hash(u.password_hash, pwd):
            session["user_id"] = u.id
            session.permanent = True
            merge_guest_data(u)
            nxt = request.args.get("next") or request.form.get("next") or ""
            return redirect(safe_next_url(nxt) if nxt else url_for("index"))
        if u and u.is_active and not u.password_hash and not phone:
            flash("Этот аккаунт создан через Google. Нажмите «Войти через Google» или восстановите пароль по e-mail.", "err")
        else:
            flash("Неверный e-mail/телефон или пароль. Проверьте раскладку и попробуйте ещё раз.", "err")
    return render_template("login.html", next_url=request.args.get("next") or request.form.get("next") or "",
                           google_ready=google_oauth_ready(), mail_ready=mail_is_configured())

@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        if not mail_is_configured():
            flash("Отправка писем временно не настроена. Позвоните нам: " + "+7 934 010-77-70 — поможем восстановить доступ.", "err")
            return render_template("forgot_password.html", email=email, mail_ready=False)
        if email:
            u = User.query.filter_by(email=email).first()
            if u and u.is_active and u.email:
                cutoff = datetime.utcnow() - timedelta(minutes=15)
                recent = PasswordResetToken.query.filter(PasswordResetToken.user_id == u.id, PasswordResetToken.created_at >= cutoff).count()
                if recent < 5:
                    raw = secrets.token_urlsafe(32)
                    db.session.add(PasswordResetToken(user_id=u.id, token_hash=password_reset_hash(raw),
                                                      expires_at=datetime.utcnow() + timedelta(minutes=30)))
                    db.session.commit()
                    link = public_link("reset-password/" + raw)
                    body = ("Здравствуйте, " + (u.name or "покупатель") + "!\n\n"
                            "Вы запросили восстановление пароля в магазине «Уценка Плюс».\n"
                            "Откройте ссылку (действует 30 минут):\n" + link + "\n\n"
                            "Если это были не вы, просто проигнорируйте письмо — старый пароль останется прежним.\n\n"
                            "Уценка Плюс · " + (os.environ.get("PUBLIC_BASE_URL") or "https://ucenka-plus-main.layero.app"))
                    if not send_email(u.email, "Восстановление пароля — Уценка Плюс", body):
                        flash("Не удалось отправить письмо. Попробуйте ещё раз через пару минут или позвоните нам.", "err")
                        return render_template("forgot_password.html", email=email, mail_ready=True)
        # Не раскрываем, зарегистрирован ли адрес: ответ одинаков для любого корректного e-mail.
        flash("Если такой e-mail зарегистрирован, мы отправили на него ссылку для восстановления. Проверьте также папку «Спам».", "ok")
        return redirect(url_for("login_page"))
    return render_template("forgot_password.html", email=request.args.get("email", ""), mail_ready=mail_is_configured())


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    u = password_reset_user(token)
    if not u:
        return render_template("reset_password.html", valid=False, token="", email=""), 410
    if request.method == "POST":
        pwd = request.form.get("password") or ""
        confirm = request.form.get("password_confirm") or ""
        if len(pwd) < PASSWORD_MIN_LENGTH:
            flash("Пароль должен быть не короче " + str(PASSWORD_MIN_LENGTH) + " символов.", "err")
        elif pwd != confirm:
            flash("Пароли не совпали. Введите новый пароль ещё раз.", "err")
        elif len(pwd) > 256:
            flash("Слишком длинный пароль.", "err")
        else:
            u.password_hash = generate_password_hash(pwd)
            if not u.provider or u.provider == "google":
                u.provider = "local"
            now = datetime.utcnow()
            PasswordResetToken.query.filter_by(user_id=u.id).update({"used_at": now}, synchronize_session=False)
            db.session.commit()
            session.clear()
            flash("Пароль успешно изменён. Войдите с новым паролем.", "ok")
            return redirect(url_for("login_page"))
    return render_template("reset_password.html", valid=True, token=token, email=u.email or "")


@app.route("/register", methods=["GET", "POST"])
def register_page():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        phone = re.sub(r"\D", "", request.form.get("phone") or "")
        name = (request.form.get("name") or "").strip()
        pwd = request.form.get("password") or ""
        if not pwd or (not email and not phone):
            flash("Укажите e-mail/телефон и пароль", "err")
            return render_template("register.html")
        if len(pwd) < PASSWORD_MIN_LENGTH or len(pwd) > 256:
            flash("Пароль должен быть от 6 до 256 символов.", "err")
            return render_template("register.html")
        existing = (User.query.filter_by(email=email).first() if email else None) or (User.query.filter_by(phone=phone).first() if phone else None)
        if existing:
            flash("Аккаунт с таким e-mail или телефоном уже есть. Войдите или восстановите доступ.", "err")
            return render_template("register.html")
        u = User(email=email or None, phone=phone or None, name=name or "Покупатель", password_hash=generate_password_hash(pwd), provider="local", bonus_balance=0.0)
        db.session.add(u); db.session.commit()
        session["user_id"] = u.id; session.permanent = True
        merge_guest_data(u)
        flash("Регистрация успешна! Теперь можно загрузить фото профиля и получать новости акций.", "ok")
        return redirect(request.args.get("next") or url_for("account_page"))
    return render_template("register.html")

@app.route("/logout")
def logout_page():
    session.pop("user_id", None)
    return redirect(url_for("index"))

@app.route("/account")
def account_page():
    u = get_user()
    if not u: return redirect(url_for("login_page", next="/account"))
    return render_template(
        "account.html",
        orders=Order.query.filter_by(user_id=u.id).order_by(Order.id.desc()).all(),
        recently_viewed=get_recently_viewed(8), recommended=get_recommendations(8),
    )

@app.route("/account/update", methods=["POST"])
def account_update():
    u = get_user()
    if not u: return redirect(url_for("login_page"))
    u.name = (request.form.get("name") or u.name).strip()
    u.phone = re.sub(r"\D", "", request.form.get("phone") or u.phone or "")
    db.session.commit()
    return redirect(url_for("account_page"))


@app.route("/account/password", methods=["POST"])
def account_password_change():
    u = get_user()
    if not u:
        return redirect(url_for("login_page", next="/account"))
    current = request.form.get("current_password") or ""
    pwd = request.form.get("new_password") or ""
    confirm = request.form.get("new_password_confirm") or ""
    if u.password_hash and not check_password_hash(u.password_hash, current):
        flash("Текущий пароль введён неверно. Пароль не изменён.", "err")
        return redirect(url_for("account_page") + "#security")
    if len(pwd) < PASSWORD_MIN_LENGTH:
        flash("Новый пароль должен быть не короче " + str(PASSWORD_MIN_LENGTH) + " символов.", "err")
        return redirect(url_for("account_page") + "#security")
    if len(pwd) > 256:
        flash("Слишком длинный пароль.", "err")
        return redirect(url_for("account_page") + "#security")
    if pwd != confirm:
        flash("Новый пароль и подтверждение не совпадают.", "err")
        return redirect(url_for("account_page") + "#security")
    if u.password_hash and check_password_hash(u.password_hash, pwd):
        flash("Новый пароль должен отличаться от текущего.", "err")
        return redirect(url_for("account_page") + "#security")
    u.password_hash = generate_password_hash(pwd)
    u.provider = "local"
    now = datetime.utcnow()
    PasswordResetToken.query.filter_by(user_id=u.id).update({"used_at": now}, synchronize_session=False)
    db.session.commit()
    flash("Пароль изменён. Используйте новый пароль при следующем входе.", "ok")
    return redirect(url_for("account_page") + "#security")



@app.route("/account/avatar", methods=["POST"])
def account_avatar():
    """Загрузить и безопасно перекодировать фото профиля (без хранения исходного файла)."""
    u = get_user()
    if not u: return redirect(url_for("login_page", next="/account"))
    f = request.files.get("avatar")
    if not f or not f.filename:
        flash("Выберите фотографию профиля", "err"); return redirect(url_for("account_page"))
    try:
        data = f.read()
        if not data or len(data) > app.config.get("MAX_CONTENT_LENGTH", 8 * 1024 * 1024):
            raise ValueError("Файл больше 8 МБ")
        img = Image.open(io.BytesIO(data)); img.load()
        img = ImageOps.exif_transpose(img)
        if getattr(img, "is_animated", False): img.seek(0)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            bg = Image.new("RGBA", img.size, (255, 255, 255, 255)); bg.alpha_composite(img); img = bg
        img = img.convert("RGB"); img.thumbnail((512, 512), Image.Resampling.LANCZOS)
        os.makedirs(AVATAR_DIR, exist_ok=True)
        old = u.avatar
        filename = f"u{u.id}_{int(time.time())}.jpg"
        img.save(os.path.join(AVATAR_DIR, filename), "JPEG", quality=90, optimize=True)
        u.avatar = filename
        db.session.commit()
        if old and old != filename:
            try:
                old_path = os.path.join(AVATAR_DIR, os.path.basename(old))
                if os.path.isfile(old_path): os.remove(old_path)
            except OSError: pass
        flash("Фото профиля обновлено", "ok")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        db.session.rollback(); flash("Не удалось загрузить фото. Нужен JPG, PNG или WEBP до 8 МБ.", "err")
    return redirect(url_for("account_page"))


@app.route("/account/avatar/delete", methods=["POST"])
def account_avatar_delete():
    u = get_user()
    if not u: return redirect(url_for("login_page"))
    old = u.avatar
    u.avatar = ""
    db.session.commit()
    if old:
        try:
            path = os.path.join(AVATAR_DIR, os.path.basename(old))
            if os.path.isfile(path): os.remove(path)
        except OSError: pass
    flash("Фото профиля удалено", "ok")
    return redirect(url_for("account_page"))


@app.route("/bonuses")
def bonuses_page():
    u = get_user()
    promos = NewsPromo.query.filter_by(is_active=True).order_by(NewsPromo.id.desc()).all()
    offers = [
        {"icon": "🔥", "title": "Уценка до −30%", "text": "Цены на уценённую технику ниже Ozon и Wildberries. Скидка уже включена в ценник.", "link": "/catalog?sort=discount", "action": "Смотреть товары"},
        {"icon": "💎", "title": "Гарантия лучшей цены −10%", "text": "Нашли дешевле в наличии? Покажите ссылку до покупки — снизим цену ещё на 10% (не более −30% от рынка).", "link": "/warranty", "action": "Условия"},
        {"icon": "🚚", "title": "Бесплатная доставка", "text": "Крупногабаритная техника по Ставрополю с бесплатной доставкой. Оплата при получении и проверке.", "link": "/contacts", "action": "Контакты"},
    ]
    return render_template("bonuses.html", balance=(u.bonus_balance or 0.0) if u else None,
                           promos=promos, offers=offers, recently_viewed=get_recently_viewed(8),
                           recommended=get_recommendations(8))


@app.route("/auth/google")
def auth_google():
    """Начало входа через Google OAuth 2.0 (Authorization Code + state)."""
    if not google_oauth_ready():
        flash("Вход через Google ещё не подключён администратором. Пока используйте e-mail и пароль.", "err")
        return redirect(url_for("login_page"))
    state = secrets.token_urlsafe(32)
    redirect_uri = (os.environ.get("GOOGLE_REDIRECT_URI") or url_for("auth_google_callback", _external=True)).strip()
    session["google_oauth_state"] = state
    session["google_oauth_redirect_uri"] = redirect_uri
    session["google_oauth_next"] = request.args.get("next") or ""
    params = {"client_id": os.environ["GOOGLE_CLIENT_ID"].strip(), "redirect_uri": redirect_uri,
              "response_type": "code", "scope": "openid email profile", "state": state,
              "prompt": "select_account", "access_type": "online"}
    return redirect("https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params))


@app.route("/auth/google/callback")
def auth_google_callback():
    if request.args.get("error"):
        flash("Вход через Google отменён или не разрешён.", "err")
        return redirect(url_for("login_page"))
    expected = session.pop("google_oauth_state", "")
    received = request.args.get("state") or ""
    redirect_uri = session.pop("google_oauth_redirect_uri", "") or (os.environ.get("GOOGLE_REDIRECT_URI") or "")
    next_url = session.pop("google_oauth_next", "")
    if not expected or not received or not hmac.compare_digest(str(expected), str(received)):
        flash("Сессия входа через Google устарела. Нажмите кнопку ещё раз.", "err")
        return redirect(url_for("login_page"))
    if not google_oauth_ready():
        flash("Вход через Google не настроен.", "err")
        return redirect(url_for("login_page"))
    code = request.args.get("code") or ""
    if not code:
        flash("Google не вернул код подтверждения. Попробуйте ещё раз.", "err")
        return redirect(url_for("login_page"))
    try:
        rr = requests.post("https://oauth2.googleapis.com/token", timeout=20, data={
            "code": code, "client_id": os.environ["GOOGLE_CLIENT_ID"].strip(),
            "client_secret": os.environ["GOOGLE_CLIENT_SECRET"].strip(),
            "redirect_uri": redirect_uri, "grant_type": "authorization_code"})
        if rr.status_code != 200 or not rr.json().get("access_token"):
            flash("Не удалось подтвердить вход через Google. Попробуйте ещё раз.", "err")
            return redirect(url_for("login_page"))
        ui = requests.get("https://www.googleapis.com/oauth2/v3/userinfo", timeout=15,
                          headers={"Authorization": "Bearer " + rr.json()["access_token"]})
        if ui.status_code != 200:
            flash("Google не передал данные профиля. Попробуйте ещё раз.", "err")
            return redirect(url_for("login_page"))
        profile = ui.json()
        subject = str(profile.get("sub") or "")
        email = (profile.get("email") or "").strip().lower()
        if not subject or not email or profile.get("email_verified") not in (True, "true", "True"):
            flash("Не удалось получить подтверждённый e-mail Google.", "err")
            return redirect(url_for("login_page"))
        ident = OAuthIdentity.query.filter_by(provider="google", subject=subject).first()
        u = db.session.get(User, ident.user_id) if ident else None
        if not u:
            u = User.query.filter(func.lower(User.email) == email).first()
        if not u:
            u = User(email=email, name=(profile.get("name") or email.split("@")[0])[:150], provider="google",
                     password_hash=None, bonus_balance=0.0, created_at=datetime.utcnow())
            db.session.add(u); db.session.flush()
        if not ident:
            db.session.add(OAuthIdentity(user_id=u.id, provider="google", subject=subject, email=email))
        db.session.commit()
        if not u.is_active:
            flash("Аккаунт отключён. Обратитесь в поддержку магазина.", "err")
            return redirect(url_for("login_page"))
    except Exception as exc:
        db.session.rollback()
        print("Google OAuth error:", type(exc).__name__, str(exc)[:160], flush=True)
        flash("Не удалось войти через Google. Попробуйте войти по e-mail или повторить позже.", "err")
        return redirect(url_for("login_page"))
    return merge_email_user_into_session(u, next_url)


@app.route("/auth/oauth/<provider>")
def auth_oauth(provider):
    if provider == "google":
        return redirect(url_for("auth_google", next=request.args.get("next", "")))
    flash("Этот способ входа пока недоступен. Используйте e-mail/пароль или Google.", "err")
    return redirect(url_for("login_page"))

@app.route("/api/fav/toggle", methods=["POST"])
def api_fav_toggle():
    pid = int((request.get_json(silent=True) or {}).get("product_id") or 0)
    if not db.session.get(Product, pid): return jsonify({"ok": False}), 404
    u = get_user()
    existing = Favorite.query.filter_by(user_id=u.id, product_id=pid).first() if u else Favorite.query.filter_by(guest_token=get_guest_token(), product_id=pid).first()
    if existing: db.session.delete(existing); in_fav = False
    else:
        db.session.add(Favorite(user_id=u.id, product_id=pid) if u else Favorite(guest_token=get_guest_token(), product_id=pid))
        in_fav = True
    db.session.commit()
    return jsonify({"ok": True, "in_fav": in_fav, "count": len(get_fav_ids())})

@app.route("/api/cart/add", methods=["POST"])
def api_cart_add():
    data = request.get_json(silent=True) or {}
    pid, qty = int(data.get("product_id") or 0), int(data.get("qty") or 1)
    if not db.session.get(Product, pid): return jsonify({"ok": False}), 404
    u = get_user()
    item = CartItem.query.filter_by(user_id=u.id, product_id=pid).first() if u else CartItem.query.filter_by(guest_token=get_guest_token(), product_id=pid).first()
    qty = max(1, min(99, qty))
    if item: item.qty = min(99, (item.qty or 1) + qty)
    else: db.session.add(CartItem(user_id=u.id, product_id=pid, qty=qty) if u else CartItem(guest_token=get_guest_token(), product_id=pid, qty=qty))
    db.session.commit()
    return jsonify({"ok": True, **cart_totals()})


def _owned_cart_item(item_id):
    item = db.session.get(CartItem, int(item_id or 0))
    if not item: return None
    u = get_user()
    if u and item.user_id == u.id: return item
    if not u and item.guest_token and item.guest_token == session.get("guest_token"): return item
    return None

@app.route("/api/cart/update", methods=["POST"])
def api_cart_update():
    data = request.get_json(silent=True) or {}
    item = _owned_cart_item(data.get("item_id"))
    if not item: return jsonify({"ok": False}), 404
    qty = int(data.get("qty") or 1)
    if qty <= 0: db.session.delete(item)
    else: item.qty = min(99, qty)
    db.session.commit()
    items = get_cart_items()
    item_subtotal = round((item.product.price or 0) * max(0, item.qty or 0), 2) if item in items and item.product else 0
    return jsonify({"ok": True, "item_subtotal": item_subtotal, **cart_totals(items)})

@app.route("/api/cart/remove", methods=["POST"])
def api_cart_remove():
    item = _owned_cart_item((request.get_json(silent=True) or {}).get("item_id"))
    if item: db.session.delete(item); db.session.commit()
    items = get_cart_items()
    return jsonify({"ok": True, **cart_totals(items)})

@app.route("/api/order", methods=["POST"])
def api_order():
    data = request.get_json(silent=True) or {}
    name, phone = (data.get("name") or "").strip(), (data.get("phone") or "").strip()
    items = get_cart_items()
    # Кнопка «Купить» у конкретного товара оформляет только его.
    if data.get("item_id"):
        items = [i for i in items if i.id == int(data.get("item_id") or 0)]
    if not name or not phone or not items: return jsonify({"ok": False, "error": "Заполните данные и корзину"}), 400
    item_rows = []
    for it in items:
        p = it.product
        if p:
            item_rows.append({"id": p.id, "name": p.name, "price": p.price or 0, "qty": max(1, int(it.qty or 1))})
    total = sum(row["price"] * row["qty"] for row in item_rows)
    u = get_user()
    order = Order(user_id=u.id if u else None, customer_name=name, phone=phone, comment=(data.get("comment") or "").strip(), delivery_method=(data.get("delivery") or "pickup"), total_amount=round(total, 2))
    db.session.add(order); db.session.flush()
    for it in items:
        db.session.add(OrderItem(order_id=order.id, product_id=it.product.id, name=it.product.name, price=it.product.price, qty=it.qty))
        db.session.add(Lead(product_id=it.product.id, name=name, phone=phone, comment=f"Заказ #{order.id}"))
        db.session.delete(it)
    html_text, plain_text, markup = build_order_notification(order, item_rows)
    db.session.commit()
    send_telegram(html_text, reply_markup=markup)
    send_max(plain_text, build_max_attachments(markup))
    return jsonify({"ok": True, "order_id": order.id})

@app.route("/product/<int:pid>/review", methods=["POST"])
def add_review(pid):
    p = Product.query.get_or_404(pid)
    u = get_user()
    rating = max(1, min(5, int(request.form.get("rating") or 5)))
    db.session.add(Review(product_id=p.id, user_id=u.id if u else None, author_name=(request.form.get("author_name") or "Покупатель").strip(), rating=rating, text=(request.form.get("text") or "").strip(), status="pending"))
    db.session.commit()
    flash("Отзыв отправлен на модерацию", "ok")
    return redirect(url_for("product", pid=p.id))

@app.route("/product/<int:pid>/question", methods=["POST"])
def add_question(pid):
    p = Product.query.get_or_404(pid)
    u = get_user()
    text = (request.form.get("text") or "").strip()
    if text:
        db.session.add(Question(product_id=p.id, user_id=u.id if u else None, author_name=(request.form.get("author_name") or "Покупатель").strip(), text=text, status="pending"))
        db.session.commit()
        flash("Вопрос отправлен на модерацию", "ok")
    return redirect(url_for("product", pid=p.id))

@app.route("/api/lead", methods=["POST"])
def api_lead():
    data = request.get_json(silent=True) or {}
    name, phone = (data.get("name") or "").strip(), (data.get("phone") or "").strip()
    if not name or not phone: return jsonify({"ok": False, "error": "Укажите имя и телефон"}), 400
    lead = Lead(product_id=data.get("product_id"), name=name, phone=phone, comment=(data.get("comment") or "").strip())
    db.session.add(lead); db.session.commit()
    prod = db.session.get(Product, lead.product_id) if lead.product_id else None
    html_text, plain_text, markup = build_lead_notification(lead, prod)
    send_telegram(html_text, reply_markup=markup)
    send_max(plain_text, build_max_attachments(markup))
    return jsonify({"ok": True})

@app.route("/test-notify")
def test_notify():
    return jsonify({"telegram": send_telegram("Тест Telegram"), "max": send_max("Тест MAX")})

@app.route("/leads-panel")
def leads_panel():
    if not check_admin(): return Response("Auth required", 401, {"WWW-Authenticate": 'Basic realm="Admin"'})
    return render_template("leads_panel.html")

@app.route("/api/leads-list")
def api_leads_list():
    if not check_admin(): return Response("Auth required", 401)
    return jsonify([{"id": l.id, "created_at": l.created_at.strftime("%d.%m.%Y %H:%M") if l.created_at else "", "name": l.name, "phone": l.phone, "comment": l.comment or "", "product": l.product.name if l.product else "", "price": l.product.price if l.product else 0} for l in Lead.query.order_by(Lead.id.desc()).limit(50).all()])

@app.route("/stock")
def stock_page():
    if not check_admin(): return Response("Auth required", 401, {"WWW-Authenticate": 'Basic realm="Admin"'})
    return render_template("stock.html")

@app.route("/api/stock/search")
def api_stock_search():
    if not check_admin(): return Response("Auth required", 401)
    q = (request.args.get("q") or "").strip()
    products = Product.query.order_by(Product.name).all()
    if q: products = [p for p in products if search_matches(q, p.name)]
    return jsonify([{"id": p.id, "name": p.name, "price": p.price, "quantity": p.quantity or 0, "category": guess_category(p)} for p in products[:80]])

@app.route("/api/stock/action", methods=["POST"])
def api_stock_action():
    if not check_admin(): return Response("Auth required", 401)
    data = request.get_json(silent=True) or {}
    p = db.session.get(Product, int(data.get("product_id") or 0))
    if not p: return jsonify({"ok": False}), 404
    action, qty, amount = data.get("action"), int(data.get("qty") or 1), float(data.get("amount") or 0)
    if action == "sale":
        p.quantity = (p.quantity or 0) - qty
        db.session.add(StockMovement(product_id=p.id, type="sale", qty=qty, amount=amount or p.price * qty, comment=data.get("comment") or ""))
    elif action == "in":
        p.quantity = (p.quantity or 0) + qty
        db.session.add(StockMovement(product_id=p.id, type="in", qty=qty, amount=amount, comment=data.get("comment") or ""))
    elif action == "adjust":
        old = p.quantity or 0; p.quantity = qty
        db.session.add(StockMovement(product_id=p.id, type="adjust", qty=p.quantity - old, amount=0, comment=data.get("comment") or ""))
    db.session.commit()
    return jsonify({"ok": True, "quantity": p.quantity})

@app.route("/api/stock/history")
def api_stock_history():
    if not check_admin(): return Response("Auth required", 401)
    return jsonify([{"id": m.id, "type": m.type, "name": m.product.name if m.product else "", "qty": m.qty, "amount": m.amount or 0, "comment": m.comment or "", "created_at": m.created_at.strftime("%d.%m.%Y %H:%M") if m.created_at else ""} for m in StockMovement.query.order_by(StockMovement.id.desc()).limit(200).all()])

@app.route("/api/stock/summary")
def api_stock_summary():
    if not check_admin(): return Response("Auth required", 401)
    now = datetime.utcnow()
    def calc(d):
        rows = StockMovement.query.filter(StockMovement.type == "sale", StockMovement.created_at >= now - timedelta(days=d)).all()
        return sum(abs(r.qty or 0) for r in rows), sum(r.amount or 0 for r in rows)
    t, w, m = calc(1), calc(7), calc(30)
    return jsonify({"today_qty": t[0], "today_sum": t[1], "week_qty": w[0], "week_sum": w[1], "month_qty": m[0], "month_sum": m[1]})

@app.route("/stock/backup-db")
def stock_backup_db():
    if not check_admin(): return Response("Auth required", 401)
    with open(get_db_path(), "rb") as f: return Response(f.read(), mimetype="application/octet-stream", headers={"Content-Disposition": "attachment; filename=ucenka.db"})

class ProtectedModelView(ModelView):
    def is_accessible(self): return check_admin()
    def inaccessible_callback(self, name, **kwargs): return ("Auth", 401, {"WWW-Authenticate": 'Basic realm="Admin"'})

class ProductAdminView(ProtectedModelView):
    form_columns = ('name', 'category', 'brand', 'price', 'ozon_price', 'wb_price', 'quantity', 'defect_description', 'description', 'specs', 'characteristics', 'images', 'source_url')
    column_searchable_list = ('name', 'brand')
    page_size = 50
    # SQLAlchemy Float по какой-то причине не попадал в автоформу Flask-Admin;
    # явно задаём FloatField, чтобы цены можно было менять в карточке товара.
    form_overrides = {'price': FloatField, 'ozon_price': FloatField, 'wb_price': FloatField}
    column_labels = {
        'id': 'ID', 'name': 'Название', 'category': 'Категория', 'brand': 'Бренд',
        'price': 'Цена продажи, ₽', 'ozon_price': 'Цена Ozon, ₽', 'wb_price': 'Цена Wildberries, ₽',
        'quantity': 'Наличие, шт.', 'defect_description': 'Описание дефекта',
        'description': 'Описание товара', 'specs': 'Характеристики для витрины (JSON)',
        'characteristics': 'Характеристики (JSON)', 'images': 'Фото (JSON-список)',
        'source_url': 'Ссылка на источник', 'created_at': 'Создан',
    }


class SearchDemandView(BaseView):
    """Админ-раздел «Спрос покупателей»: все поиски, фото, клиенты и что нашли/не нашли."""
    def is_accessible(self):
        return check_admin()

    def inaccessible_callback(self, name, **kwargs):
        return Response("Auth required", 401, {"WWW-Authenticate": 'Basic realm="Admin"'})

    @expose("/")
    def index(self):
        if not check_admin():
            return Response("Auth required", 401, {"WWW-Authenticate": 'Basic realm="Admin"'})
        mode = (request.args.get("mode") or "").strip()
        status = (request.args.get("status") or "").strip()
        q = (request.args.get("q") or "").strip()
        query = SearchEvent.query
        if mode in ("text", "photo"): query = query.filter(SearchEvent.mode == mode)
        if status == "found": query = query.filter(SearchEvent.found.is_(True))
        elif status == "not_found": query = query.filter(SearchEvent.found.is_(False))
        if q:
            like = f"%{q}%"
            query = query.filter(or_(SearchEvent.query_text.ilike(like), SearchEvent.recognized_title.ilike(like),
                                     SearchEvent.brand.ilike(like), SearchEvent.model.ilike(like),
                                     SearchEvent.category_name.ilike(like)))
        events = query.order_by(SearchEvent.created_at.desc(), SearchEvent.id.desc()).limit(500).all()
        total = SearchEvent.query.count()
        not_found = SearchEvent.query.filter(SearchEvent.found.is_(False)).count()
        photo_count = SearchEvent.query.filter(SearchEvent.mode == "photo").count()
        today = datetime.utcnow().date()
        today_count = SearchEvent.query.filter(SearchEvent.created_at >= datetime.combine(today, datetime.min.time())).count()
        # Топ запросов, которые чаще всего не нашли товар.
        miss_rows = SearchEvent.query.filter(SearchEvent.found.is_(False)).order_by(SearchEvent.created_at.desc()).limit(2000).all()
        misses = Counter()
        for e in miss_rows:
            label = (e.recognized_title or e.query_text or "").strip()
            if e.mode == "photo": label = e.category_name or e.model or e.brand or "Фото без точного совпадения"
            if label: misses[label[:120]] += 1
        top_misses = misses.most_common(8)
        return render_template("admin_search_demand.html", events=events, total=total, not_found=not_found,
                               photo_count=photo_count, today_count=today_count, top_misses=top_misses,
                               f_mode=mode, f_status=status, f_q=q)


admin = Admin(app, name="Уценка Плюс — админка", theme=Bootstrap4Theme())
for model in [Category, Product, Lead, StockMovement, User, Review, Question, Order, OrderItem, NewsPromo, Favorite, CartItem]:
    admin.add_view(ProductAdminView(model, db.session) if model is Product else ProtectedModelView(model, db.session))
admin.add_view(SearchDemandView(name="Спрос покупателей", endpoint="search_demand"))


@app.route("/admin-search-demand/thumbnail/<int:eid>")
def search_demand_thumbnail(eid):
    if not check_admin():
        return Response("Auth required", 401, {"WWW-Authenticate": 'Basic realm="Admin"'})
    e = db.session.get(SearchEvent, eid)
    if not e or not e.thumbnail:
        return Response(status=404)
    return Response(e.thumbnail, mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

@app.before_request
def _ensure_tables():
    if not getattr(app, "_db_ready", False):
        ensure_database_ready()


try:
    # При старте gunicorn таблицы/первичное наполнение PostgreSQL выполняются один раз.
    with app.app_context():
        ensure_database_ready()
except Exception as _startup_db_error:
    print("DB bootstrap deferred:", repr(_startup_db_error), flush=True)

if __name__ == "__main__":
    with app.app_context(): ensure_database_ready()
    app.run(debug=False, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
