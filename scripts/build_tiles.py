"""把公共网格上的 RGB 结果重投影到 EPSG:3857 并切成 z11–14 静态瓦片（离线可用的本地瓦片）。

用法: python scripts/build_tiles.py [--cache DIR] [--out DIR] [--minzoom 11] [--maxzoom 14]
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.warp import reproject

ROOT = pathlib.Path(__file__).resolve().parent.parent
UTM = "EPSG:32649"
WIDE = (112.60, 27.95, 113.40, 28.50)
WEBMERC = "EPSG:3857"
TILE = 256


def lonlat_to_merc(lon, lat):
    x = lon * 20037508.34 / 180.0
    y = math.log(math.tan((90 + lat) * math.pi / 360.0)) / (math.pi / 180.0) * 20037508.34 / 180.0
    return x, y


def tile_xy(lon, lat, z):
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2.0 * n)
    return x, y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="/tmp/raster/cache")
    ap.add_argument("--out", default=str(ROOT / "public/tiles"))
    ap.add_argument("--minzoom", type=int, default=11)
    ap.add_argument("--maxzoom", type=int, default=14)
    args = ap.parse_args()

    cache = pathlib.Path(args.cache)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    d = np.load(cache / "matched.npz")
    tr = d["transform"]
    transform = rasterio.transform.Affine.from_gdal(*tr)

    meta = {}
    for year in ("1988", "2020"):
        rgb = d[f"rgb_{year}"]
        h, w, _ = rgb.shape
        tmp = out / year
        count = 0
        src = rgb.transpose(2, 0, 1)
        for z in range(args.minzoom, args.maxzoom + 1):
            res = 156543.03392804097 / (2 ** z)
            x0, y0 = tile_xy(WIDE[0], WIDE[3], z)
            x1, y1 = tile_xy(WIDE[2], WIDE[1], z)
            nx, ny = x1 - x0 + 1, y1 - y0 + 1
            left = x0 * TILE * res - 20037508.342789244
            top = 20037508.342789244 - y0 * TILE * res
            dst = np.zeros((3, ny * TILE, nx * TILE), np.uint8)
            reproject(
                src, dst,
                src_transform=transform, src_crs=UTM,
                dst_transform=from_origin(left, top, res, res), dst_crs=WEBMERC,
                resampling=Resampling.bilinear, src_nodata=None, dst_nodata=0,
            )
            for iy in range(ny):
                for ix in range(nx):
                    tile = dst[:, iy * TILE:(iy + 1) * TILE, ix * TILE:(ix + 1) * TILE]
                    if not tile.any():
                        continue
                    path = tmp / str(z) / str(x0 + ix)
                    path.mkdir(parents=True, exist_ok=True)
                    Image.fromarray(tile.transpose(1, 2, 0)).save(
                        path / f"{y0 + iy}.jpg", "JPEG", quality=82, optimize=True, subsampling=1
                    )
                    count += 1
        meta[year] = count
        print(f"{year}: {count} 张瓦片")

    tile_meta = {
        "crs": "EPSG:3857",
        "minzoom": args.minzoom,
        "maxzoom": args.maxzoom,
        "bounds": list(WIDE),
        "tileSize": TILE,
        "periods": [
            {"id": "1988", "label": "1988-09-28", "sensor": "Landsat 5 TM", "tiles": meta["1988"]},
            {"id": "2020", "label": "2020-10-22", "sensor": "Landsat 8 OLI", "tiles": meta["2020"]},
        ],
    }
    (out / "meta.json").write_text(json.dumps(tile_meta, ensure_ascii=False, indent=2))
    total = sum(meta.values())
    size = sum(f.stat().st_size for f in out.rglob("*.jpg")) / 1e6
    print(f"合计 {total} 张，{size:.1f} MB")


if __name__ == "__main__":
    main()
