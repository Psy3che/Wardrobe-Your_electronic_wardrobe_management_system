"""对一组图片批量运行流水线并输出 CSV，用于论文中的质量分流/分割/耗时记录（NFR-07）。

用法：python scripts/evaluate_pipeline.py demo_data/*.jpg --out eval.csv [--tier full]
若同目录存在 <name>_mask.png 真值蒙版，则额外计算 IoU。
"""
import argparse
import csv
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.pipeline import enhancement, quality, recognition, segmentation  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="+")
    ap.add_argument("--out", default="eval.csv")
    ap.add_argument("--tier", default="basic")
    args = ap.parse_args()
    rows = []
    for path in args.images:
        bgr = cv2.imread(path)
        if bgr is None:
            continue
        t0 = time.perf_counter()
        rep = quality.assess_image(bgr)
        t1 = time.perf_counter()
        seg = segmentation.segment(bgr)
        t2 = time.perf_counter()
        quality.route(quality.assess_completeness(rep, seg.mask))
        enh = enhancement.enhance(bgr, seg.mask, args.tier) if rep.route == "enhance" else None
        t3 = time.perf_counter()
        rec = recognition.recognize(bgr, seg.mask)
        t4 = time.perf_counter()
        gt_path = Path(path).with_name(Path(path).stem + "_mask.png")
        iou = ""
        if gt_path.exists():
            gt = cv2.imread(str(gt_path), cv2.IMREAD_GRAYSCALE) > 127
            pred = seg.mask > 127
            iou = round(float((gt & pred).sum() / max(1, (gt | pred).sum())), 4)
        rows.append({
            "image": Path(path).name, "route": rep.route, "score": round(rep.total_score, 3),
            "sharpness": round(rep.sharpness, 2), "brightness": round(rep.brightness, 1),
            "mask_area": round(rep.mask_area_ratio or 0, 3), "border_touch": round(rep.border_touch or 0, 3),
            "seg_method": seg.method, "iou": iou, "enhance_mode": enh.mode if enh else "",
            "category": rec.category, "color": rec.color, "season": rec.season,
            "pending": "|".join(rec.pending),
            "t_quality_ms": int((t1 - t0) * 1000), "t_seg_ms": int((t2 - t1) * 1000),
            "t_enh_ms": int((t3 - t2) * 1000), "t_rec_ms": int((t4 - t3) * 1000),
        })
        print(rows[-1])
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("written", args.out)


if __name__ == "__main__":
    main()
