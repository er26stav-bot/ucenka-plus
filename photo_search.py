# -*- coding: utf-8 -*-
"""Локальный поиск товаров по фотографии.

Работает без внешних сервисов: перцептивный pHash (DCT) + цветовые признаки.
Индекс строится скриптом build_photo_index.py по фотографиям товаров.
"""
from __future__ import annotations

import json
import io
import math
import os
import threading
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

_INDEX = None
_LOCK = threading.Lock()
_DCT = None


def _dct_matrix(n=32):
    global _DCT
    if _DCT is None:
        k = np.arange(n, dtype=np.float32)[:, None]
        i = np.arange(n, dtype=np.float32)[None, :]
        m = np.cos(np.pi * (2 * i + 1) * k / (2 * n)) * np.sqrt(2.0 / n)
        m[0, :] = np.sqrt(1.0 / n)
        _DCT = m
    return _DCT


def _open_image(image_or_bytes):
    if isinstance(image_or_bytes, Image.Image):
        img = image_or_bytes
    elif isinstance(image_or_bytes, (bytes, bytearray)):
        img = Image.open(io.BytesIO(image_or_bytes))
    else:
        img = Image.open(image_or_bytes)
    img = ImageOps.exif_transpose(img)
    if getattr(img, "is_animated", False):
        img.seek(0)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        bg.alpha_composite(rgba)
        img = bg
    return img.convert("RGB")


def signature(image_or_bytes) -> dict:
    """Compute pHash (64 bits) + color histogram + spatial color layout."""
    img = _open_image(image_or_bytes)
    # --- pHash: DCT top-left 8x8 coefficients, compare with median (DC excluded) ---
    gray = np.asarray(img.convert("L").resize((32, 32), Image.Resampling.LANCZOS), dtype=np.float32)
    dm = _dct_matrix(32)
    low = (dm @ gray @ dm.T)[:8, :8].copy()
    flat = low.reshape(-1)
    bits = flat[1:] > np.median(flat[1:])
    value = 0
    for b in bits:
        value = (value << 1) | int(bool(b))
    value <<= 1  # keep 64-bit-looking hex, last bit unused
    # --- HSV color histogram 12 x 4 x 4 ---
    hsv = np.asarray(img.convert("HSV").resize((96, 96), Image.Resampling.LANCZOS), dtype=np.uint8).reshape(-1, 3)
    hb = (hsv[:, 0].astype(np.int32) * 12 // 256)
    sb = (hsv[:, 1].astype(np.int32) * 4 // 256)
    vb = (hsv[:, 2].astype(np.int32) * 4 // 256)
    ind = hb * 16 + sb * 4 + vb
    hist = np.bincount(ind, minlength=192).astype(np.float32)
    hist /= max(1.0, float(hist.sum()))
    hist = np.sqrt(hist)
    hist /= max(1e-9, float(np.linalg.norm(hist)))
    hist_q = [int(round(float(x) * 1000)) for x in hist]
    # --- 4x4 spatial color layout ---
    small = np.asarray(img.resize((4, 4), Image.Resampling.BOX), dtype=np.float32).reshape(-1)
    return {"phash": f"{value:016x}", "hist": hist_q, "spatial": [int(x) for x in small]}


def _vectors(item):
    return int(item["phash"], 16), item["hist"], item["spatial"]


def load_index():
    global _INDEX
    if _INDEX is None:
        with _LOCK:
            if _INDEX is None:
                path = os.path.join(os.path.dirname(__file__), "data", "photo_index.json")
                with open(path, encoding="utf-8") as f:
                    raw = json.load(f)
                items = []
                for it in raw["items"]:
                    items.append({
                        "product_id": int(it["product_id"]), "image": it.get("image", ""),
                        "phash": int(it["phash"], 16),
                        "hist": np.asarray(it["hist"], dtype=np.float32) / 1000.0,
                        "spatial": np.asarray(it["spatial"], dtype=np.float32) / 255.0,
                    })
                _INDEX = items
    return _INDEX


def search(image_or_bytes, limit=24, exact_bits=4, exact_score=0.965):
    """Return [{product_id, score, distance, exact}], best image per product.

    Products with nearly identical perceptual hash are returned first (exact).
    All other products follow by combined visual similarity.
    """
    sig = signature(image_or_bytes)
    qhash = int(sig["phash"], 16)
    qh = np.asarray(sig["hist"], dtype=np.float32) / 1000.0
    qs = np.asarray(sig["spatial"], dtype=np.float32) / 255.0
    qh_n = max(1e-9, float(np.linalg.norm(qh)))
    qs_n = max(1e-9, float(np.linalg.norm(qs)))
    best = {}
    for it in load_index():
        hd = (qhash ^ it["phash"]).bit_count()
        hsim = float(np.dot(qh, it["hist"]) / (qh_n * max(1e-9, float(np.linalg.norm(it["hist"])))))
        ssim = float(np.dot(qs, it["spatial"]) / (qs_n * max(1e-9, float(np.linalg.norm(it["spatial"])))))
        hsim = max(-1.0, min(1.0, hsim))
        ssim = max(-1.0, min(1.0, ssim))
        score = 0.56 * (1.0 - hd / 64.0) + 0.29 * ((hsim + 1.0) / 2.0) + 0.15 * ((ssim + 1.0) / 2.0)
        prev = best.get(it["product_id"])
        cand = {"product_id": it["product_id"], "score": score, "distance": hd, "exact": hd <= exact_bits and score >= exact_score}
        if prev is None or (cand["exact"] and not prev["exact"]) or (cand["exact"] == prev["exact"] and (hd < prev["distance"] if cand["exact"] else score > prev["score"])):
            best[it["product_id"]] = cand
    rows = list(best.values())
    exact = sorted([r for r in rows if r["exact"]], key=lambda r: (r["distance"], -r["score"]))
    similar = sorted([r for r in rows if not r["exact"]], key=lambda r: -r["score"])
    # always put exact matches first; limit applies after exact-first ordering
    return (exact + similar)[:limit]


def thumbnail_data_uri(image_or_bytes, max_side=240):
    """Small JPEG preview for results page (upload itself is not stored on disk)."""
    import base64, io
    img = _open_image(image_or_bytes)
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
