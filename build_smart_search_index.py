# -*- coding: utf-8 -*-
"""Пересобрать индекс CLIP для умного поиска по фото.

Запуск: python build_smart_search_index.py
Модель: models/vision/clip_vision_int8.onnx (лежит в проекте, интернет не нужен).
Результат: data/visual_index.npz.
"""
import json
import os
import sqlite3
import sys
import time

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "models", "vision", "clip_vision_int8.onnx")
OUT_PATH = os.path.join(BASE_DIR, "data", "visual_index.npz")

CLIP_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
CLIP_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)
IMAGE_SIZE = 224


def preprocess_clip(img):
    """Точная предобработка Xenova/clip-vit-base-patch32: RGB, shortest edge 224, center crop, CLIP normalize."""
    img = ImageOps.exif_transpose(img)
    if getattr(img, "is_animated", False):
        img.seek(0)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        bg.alpha_composite(rgba)
        img = bg
    img = img.convert("RGB")
    w, h = img.size
    ratio = IMAGE_SIZE / min(w, h)
    nw, nh = max(IMAGE_SIZE, round(w * ratio)), max(IMAGE_SIZE, round(h * ratio))
    img = img.resize((nw, nh), Image.Resampling.BICUBIC)
    left, top = (nw - IMAGE_SIZE) // 2, (nh - IMAGE_SIZE) // 2
    img = img.crop((left, top, left + IMAGE_SIZE, top + IMAGE_SIZE))
    arr = np.asarray(img, dtype=np.float32) / 255.0
    arr = (arr - CLIP_MEAN) / CLIP_STD
    return arr.transpose(2, 0, 1)


def normalize_vectors(a):
    a = np.asarray(a, dtype=np.float32)
    norms = np.linalg.norm(a, axis=-1, keepdims=True)
    return a / np.maximum(norms, 1e-9)


def embed_images(session, images, batch_size=1):
    """images: iterable PIL.Image or paths. Returns L2-normalized float32 embeddings."""
    out = []
    batch = []
    for item in images:
        img = item if isinstance(item, Image.Image) else Image.open(item)
        batch.append(preprocess_clip(img))
        if len(batch) >= batch_size:
            out.append(session.run(None, {"pixel_values": np.stack(batch)})[0])
            batch = []
    if batch:
        out.append(session.run(None, {"pixel_values": np.stack(batch)})[0])
    return normalize_vectors(np.concatenate(out, axis=0))


def main():
    ort.set_default_logger_severity(3)
    t0 = time.time()
    con = sqlite3.connect(os.path.join(BASE_DIR, "ucenka.db"))
    rows = con.execute("select id, images from product order by id").fetchall()
    con.close()
    product_ids, image_paths, embs = [], [], []
    sess = ort.InferenceSession(MODEL_PATH, providers=["CPUExecutionProvider"])
    done = 0
    for pid, images in rows:
        for rel in json.loads(images or "[]"):
            path = os.path.join(BASE_DIR, rel.lstrip("/\\"))
            if not os.path.isfile(path):
                continue
            with Image.open(path) as img:
                emb = embed_images(sess, [img], batch_size=1)[0]
            product_ids.append(pid)
            image_paths.append(rel)
            embs.append(emb)
            done += 1
            if done % 100 == 0:
                print(f"{done} images, {time.time() - t0:.0f}s", flush=True)
    arr = np.asarray(embs, dtype=np.float32)
    ids = np.asarray(product_ids, dtype=np.int32)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    np.savez_compressed(OUT_PATH, product_ids=ids, image_paths=np.asarray(image_paths), embeddings=arr)
    print("saved", OUT_PATH, arr.shape, os.path.getsize(OUT_PATH), "bytes", f"{time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
