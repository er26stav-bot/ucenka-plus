# -*- coding: utf-8 -*-
"""Пересчитать индекс поиска по фотографиям товаров: python build_photo_index.py"""
import json
import os
import sqlite3
from datetime import datetime

from PIL import Image
from photo_search import signature

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def main():
    db_path = os.path.join(BASE_DIR, "ucenka.db")
    con = sqlite3.connect(db_path)
    rows = con.execute("select id, images from product order by id").fetchall()
    con.close()
    items = []
    for pid, images in rows:
        for rel in json.loads(images or "[]"):
            path = os.path.join(BASE_DIR, rel.lstrip("/\\"))
            if not os.path.isfile(path):
                continue
            try:
                with Image.open(path) as img:
                    sig = signature(img)
                sig["product_id"] = pid
                sig["image"] = rel
                items.append(sig)
            except Exception as exc:
                print("skip", pid, rel, exc)
    out_dir = os.path.join(BASE_DIR, "data")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "photo_index.json")
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "generated_at": datetime.now().isoformat(timespec="seconds"), "items": items}, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, out)
    print("indexed", len(items), "images for", len(set(x["product_id"] for x in items)), "products ->", out, os.path.getsize(out))


if __name__ == "__main__":
    main()
