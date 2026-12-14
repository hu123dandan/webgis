"""按窗口从 Microsoft Planetary Computer 读取两景 Landsat L2 数据，做 QA 云掩膜与直方图匹配。

只下载研究区窗口内的像元（/vsicurl 范围读取），不落整景。
单条连接的下载速度受环境出口带宽限制，因此每个波段一个进程并行拉取，结果按波段缓存在本地，
重复运行会自动跳过已完成的波段。

输出:
  <cache>/raw/*.npz              原始 DN 窗口 + 仿射变换（断点续传用）
  <cache>/<year>.npz             公共 30m 网格上的反射率 / NDVI / 有效掩膜
  <cache>/matched.npz            直方图匹配后的两期真彩色
  data/previews/*.jpg            广角区、主研究区的单期与并排预览（用于目视校验对齐）

用法: python scripts/fetch_scenes.py [--workers 10]
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor

for k, v in {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "GDAL_HTTP_MAX_RETRY": "6",
    "GDAL_HTTP_RETRY_DELAY": "2",
    "CPL_VSIL_CURL_CACHE_SIZE": "50000000",
}.items():
    os.environ.setdefault(k, v)

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import Window, from_bounds

ROOT = pathlib.Path(__file__).resolve().parent.parent
SAS_URL = "https://planetarycomputer.microsoft.com/api/sas/v1/token/landsat-c2-l2"
UTM = "EPSG:32649"

WIDE = (112.60, 27.95, 113.40, 28.50)
MAIN = (112.85, 28.05, 113.15, 28.35)

SCALE, OFFSET = 0.0000275, -0.2  # C2 L2 地表反射率缩放系数（L5/L8 相同）
QA_CLOUD_BITS = (1, 2, 3, 4)  # dilated cloud / cirrus / cloud / cloud shadow

SCENES = {
    # 基准期说明：原定 1988-10-14（整景云量 2%）在长沙城区上空有局部积云，
    # 星沙点位 1 km 缓冲区 77% 被云/云影遮挡，无法支撑第 4 个教学点；
    # 因此改用同季、长沙上空 0% 云的 1988-09-28 场景（整景云量 23%，云在城区之外）。
    # 想改回 10-14：把 item 换成 data/item_1988_1014.json 并清空缓存重跑。
    1988: {"item": "data/item_1988_0928.json", "label": "1988-09-28 Landsat 5 TM"},
    2020: {"item": "data/item_2020.json", "label": "2020-10-22 Landsat 8 OLI"},
}
ASSETS = [("red", "red"), ("green", "green"), ("blue", "blue"), ("nir", "nir08")]


def sas_token() -> str:
    with urllib.request.urlopen(SAS_URL, timeout=60) as resp:
        return json.load(resp)["token"]


def scene_bounds_utm():
    return transform_bounds("EPSG:4326", UTM, *WIDE)


def fetch_band(task) -> str:
    """单个波段窗口：/vsicurl 只拉取该窗口涉及的数据块，结果写入缓存。"""
    year, asset, item_path, cache_dir = task
    out = cache_dir / "raw" / f"{year}_{asset}.npz"
    if out.exists():
        return f"{year} {asset} 已缓存，跳过"
    item = json.load(open(ROOT / item_path))
    token = sas_token()
    path = "/vsicurl/" + item["assets"][asset]["href"] + "?" + token
    t0 = time.time()
    with rasterio.open(path) as ds:
        w = from_bounds(*scene_bounds_utm(), transform=ds.transform)
        w = Window(int(np.floor(w.col_off)), int(np.floor(w.row_off)),
                   int(np.ceil(w.width)) + 1, int(np.ceil(w.height)) + 1)
        data = ds.read(1, window=w).astype(np.float32)
        transform = ds.window_transform(w)
    np.savez_compressed(out, data=data, transform=np.array(transform.to_gdal()))
    size = out.stat().st_size / 1e6
    return f"{year} {asset}: {data.shape} {size:.1f}MB {time.time()-t0:.0f}s"


def common_grid(bounds_4326, res=30.0):
    b = transform_bounds("EPSG:4326", UTM, *bounds_4326)
    left = np.floor(b[0] / res) * res
    bottom = np.floor(b[1] / res) * res
    right = np.ceil(b[2] / res) * res
    top = np.ceil(b[3] / res) * res
    return from_origin(left, top, res, res), int(round((top - bottom) / res)), int(round((right - left) / res))


def cdf_match(src: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """把 src 的反射率分布按分位数映射到 ref（以 1988 为基准），消除传感器/大气差异。"""
    s, r = src[np.isfinite(src)], ref[np.isfinite(ref)]
    if s.size == 0 or r.size == 0:
        return src
    qs = np.linspace(0.0, 1.0, 2049)
    s_q = np.maximum.accumulate(np.quantile(s[::7], qs))
    r_q = np.quantile(r[::7], qs)
    out = np.interp(src, s_q, r_q)
    out[~np.isfinite(src)] = np.nan
    return out


def stretch(rgb: np.ndarray, lo_q=2.0, hi_q=98.0, gamma=1.0) -> np.ndarray:
    bands = []
    for i in range(3):
        b = rgb[..., i]
        lo, hi = np.percentile(b[np.isfinite(b)], [lo_q, hi_q])
        x = np.clip((b - lo) / max(hi - lo, 1e-6), 0, 1)
        bands.append((x ** gamma) * 255)
    return np.stack(bands, -1).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="/tmp/raster/cache")
    ap.add_argument("--preview", default=str(ROOT / "data/previews"))
    ap.add_argument("--workers", type=int, default=10)
    args = ap.parse_args()
    cache = pathlib.Path(args.cache)
    (cache / "raw").mkdir(parents=True, exist_ok=True)
    prev = pathlib.Path(args.preview)
    prev.mkdir(parents=True, exist_ok=True)

    grid, H, W = common_grid(WIDE)
    print(f"公共网格 {W}x{H} @30m", flush=True)

    tasks = []
    for year, cfg in SCENES.items():
        for name, asset in ASSETS:
            tasks.append((year, asset, cfg["item"], cache))
        tasks.append((year, "qa_pixel", cfg["item"], cache))

    print(f"并行读取 {len(tasks)} 个波段窗口（每进程一条连接）…", flush=True)
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        for msg in ex.map(fetch_band, tasks):
            print("  " + msg, flush=True)

    out = {}
    for year in SCENES:
        dst = {}
        for name, asset in ASSETS:
            raw = np.load(cache / "raw" / f"{year}_{asset}.npz")
            arr = np.zeros((H, W), np.float32)
            reproject(
                raw["data"], arr,
                src_transform=rasterio.transform.Affine.from_gdal(*raw["transform"]), src_crs=UTM,
                dst_transform=grid, dst_crs=UTM,
                resampling=Resampling.bilinear, src_nodata=0, dst_nodata=np.nan,
            )
            dst[name] = arr * SCALE + OFFSET
        qa_raw = np.load(cache / "raw" / f"{year}_qa_pixel.npz")
        qa = np.zeros((H, W), np.float32)
        reproject(
            qa_raw["data"], qa,
            src_transform=rasterio.transform.Affine.from_gdal(*qa_raw["transform"]), src_crs=UTM,
            dst_transform=grid, dst_crs=UTM,
            resampling=Resampling.nearest, dst_nodata=0,
        )
        qa = qa.astype(np.uint16)
        mask = np.zeros((H, W), bool)
        for bit in QA_CLOUD_BITS:
            mask |= ((qa >> bit) & 1).astype(bool)
        mask |= (qa & 1) == 1
        for k in dst:
            dst[k][mask] = np.nan
        print(f"[{year}] 云/云影/填充占比 {mask.mean()*100:.2f}%", flush=True)

        ndvi = (dst["nir"] - dst["red"]) / (dst["nir"] + dst["red"] + 1e-6)
        out[year] = {"refl": dst, "ndvi": ndvi, "mask": mask}
        np.savez_compressed(
            cache / f"{year}.npz", transform=np.array(grid.to_gdal()),
            ndvi=ndvi.astype(np.float32), mask=mask.astype(np.uint8),
            **{f"refl_{k}": v.astype(np.float32) for k, v in dst.items()},
        )

    ref, cur = out[1988], out[2020]
    matched = {k: cdf_match(cur["refl"][k], ref["refl"][k]) for k in ("red", "green", "blue")}
    rgb_1988 = stretch(np.stack([ref["refl"][k] for k in ("red", "green", "blue")], -1))
    rgb_2020 = stretch(np.stack([matched[k] for k in ("red", "green", "blue")], -1))
    np.savez_compressed(
        cache / "matched.npz", transform=np.array(grid.to_gdal()),
        rgb_1988=rgb_1988, rgb_2020=rgb_2020,
        mask_1988=ref["mask"].astype(np.uint8), mask_2020=cur["mask"].astype(np.uint8),
    )

    def crop(bounds):
        b = transform_bounds("EPSG:4326", UTM, *bounds)
        x0 = int(max(0, (b[0] - grid.c) / 30))
        x1 = int(min(W, (b[2] - grid.c) / 30))
        y0 = int(max(0, (grid.f - b[3]) / 30))
        y1 = int(min(H, (grid.f - b[1]) / 30))
        return y0, y1, x0, x1

    for name, bounds, width_px in (("wide", WIDE, 1400), ("main", MAIN, 1200)):
        y0, y1, x0, x1 = crop(bounds)
        a = Image.fromarray(rgb_1988[y0:y1, x0:x1])
        b = Image.fromarray(rgb_2020[y0:y1, x0:x1])
        a.save(prev / f"{name}_1988.jpg", quality=88)
        b.save(prev / f"{name}_2020.jpg", quality=88)
        h = int(width_px * a.height / a.width)
        a_s = a.resize((width_px, h), Image.LANCZOS)
        b_s = b.resize((width_px, h), Image.LANCZOS)
        side = Image.new("RGB", (width_px * 2 + 12, h), (20, 20, 20))
        side.paste(a_s, (0, 0))
        side.paste(b_s, (width_px + 12, 0))
        side.save(prev / f"{name}_compare.jpg", quality=88)
        Image.blend(a_s, b_s, 0.5).save(prev / f"{name}_blend.jpg", quality=88)
        print(f"预览 {name}: {a.size}", flush=True)
    print("完成", flush=True)


if __name__ == "__main__":
    main()
