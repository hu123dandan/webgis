"""统计五个教学点位 1 km 缓冲区内的 NDVI 与地物占比（1988 vs 2020），作为课堂“找证据”的量化数据。

输出: public/data/evidence.json
用法: python scripts/build_evidence.py [--cache DIR]
"""
from __future__ import annotations

import argparse
import json
import pathlib

import numpy as np
import rasterio
from rasterio.transform import Affine
from rasterio.warp import transform

ROOT = pathlib.Path(__file__).resolve().parent.parent
UTM = "EPSG:32649"
BUFFER_M = 1000.0
VEG_NDVI = 0.45
WATER_NDWI = 0.1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="/tmp/raster/cache")
    args = ap.parse_args()
    cache = pathlib.Path(args.cache)
    points = json.load(open(ROOT / "public/data/points.json"))

    data = {}
    for year in (1988, 2020):
        d = np.load(cache / f"{year}.npz")
        data[year] = {
            "red": d["refl_red"], "nir": d["refl_nir"], "green": d["refl_green"],
            "transform": Affine.from_gdal(*d["transform"]), "mask": d["mask"].astype(bool),
        }

    out = {}
    for year, d in data.items():
        ndvi = (d["nir"] - d["red"]) / (d["nir"] + d["red"] + 1e-6)
        ndwi = (d["green"] - d["nir"]) / (d["green"] + d["nir"] + 1e-6)
        ndvi[d["mask"]] = np.nan
        ndwi[d["mask"]] = np.nan
        out[year] = {"ndvi": ndvi, "ndwi": ndwi, "transform": d["transform"]}

    result = {}
    for p in points:
        xs, ys = transform("EPSG:4326", UTM, [p["lon"]], [p["lat"]])
        px, py = xs[0], ys[0]
        row = {}
        for year in (1988, 2020):
            tr = out[year]["transform"]
            col = int((px - tr.c) / tr.a)
            r = int((py - tr.f) / tr.e)
            half = int(round(BUFFER_M / tr.a))
            r0, r1 = max(0, r - half), r + half
            c0, c1 = max(0, col - half), col + half
            ndvi = out[year]["ndvi"][r0:r1, c0:c1]
            ndwi = out[year]["ndwi"][r0:r1, c0:c1]
            valid = np.isfinite(ndvi) & np.isfinite(ndwi)
            water = valid & (ndwi > WATER_NDWI)
            land = valid & ~water
            row[year] = {
                "ndvi": float(np.nanmean(ndvi[land])) if land.any() else float("nan"),
                "veg": float((land & (ndvi > VEG_NDVI)).sum() / max(land.sum(), 1)),
                "water": float(water.sum() / max(valid.sum(), 1)),
                "valid": float(valid.mean()),
            }
        result[p["id"]] = {
            "ndvi1988": round(row[1988]["ndvi"], 3),
            "ndvi2020": round(row[2020]["ndvi"], 3),
            "ndviDelta": round(row[2020]["ndvi"] - row[1988]["ndvi"], 3),
            "veg1988": round(row[1988]["veg"], 3),
            "veg2020": round(row[2020]["veg"], 3),
            "water1988": round(row[1988]["water"], 3),
            "water2020": round(row[2020]["water"], 3),
            "valid1988": round(row[1988]["valid"], 3),
            "valid2020": round(row[2020]["valid"], 3),
        }
        print(p["id"], result[p["id"]])

    result["_meta"] = {
        "bufferM": BUFFER_M,
        "resolution": 30,
        "vegThreshold": VEG_NDVI,
        "waterThreshold": WATER_NDWI,
        "note": "NDVI 仅在非水体、非云像元上统计，使用原始地表反射率（未做跨传感器匹配）；两期季节相差约 3 周，NDVI 绝对值受物候影响。",
    }
    (ROOT / "public/data/evidence.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print("写出 public/data/evidence.json")


if __name__ == "__main__":
    main()
