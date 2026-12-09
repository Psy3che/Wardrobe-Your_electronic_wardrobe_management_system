"""衣物自动分割（FR-03，5.3 节）。

后端按优先级可选：
1. ``sam``    —— Segment Anything 提示式分割（需安装 segment-anything 并配置权重）；
2. ``rembg``  —— U^2-Net 显著性分割（需安装 rembg）；
3. ``grabcut``—— 传统兜底：背景颜色建模 + 边缘信息生成粗蒙版，再用 GrabCut 精修。

``auto`` 依次尝试可用后端；任一后端异常或得到空结果都会退回传统兜底（表6）。
所有结果统一做孔洞填充、去碎块与边缘羽化。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np

from ..config import get_settings
from .imaging import resize_long

log = logging.getLogger(__name__)

Box = Tuple[int, int, int, int]  # x0, y0, x1, y1（原图坐标）
Point = Tuple[int, int]


@dataclass
class SegmentationResult:
    mask: np.ndarray  # uint8 0..255，已羽化，与原图同分辨率
    method: str
    candidates: int = 1  # 检出的大块候选数量
    notes: List[str] = field(default_factory=list)


# ---------------------------------------------------------------- 后处理
def _fill_holes(binary: np.ndarray) -> np.ndarray:
    h, w = binary.shape
    padded = cv2.copyMakeBorder(binary, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    cv2.floodFill(padded, np.zeros((h + 4, w + 4), np.uint8), (0, 0), 255)
    holes = cv2.bitwise_not(padded)[1:-1, 1:-1]
    return binary | holes


def postprocess(binary: np.ndarray, point: Optional[Point] = None) -> Tuple[np.ndarray, int]:
    """二值蒙版 -> 去碎块、孔洞填充、羽化。返回 (羽化蒙版, 大块候选数)。"""
    binary = (binary > 127).astype(np.uint8) * 255
    h, w = binary.shape
    k = max(3, int(min(h, w) * 0.006) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
    binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel, iterations=2)

    n, labels, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    if n <= 1:
        return np.zeros_like(binary), 0
    areas = stats[1:, cv2.CC_STAT_AREA]
    order = np.argsort(areas)[::-1] + 1
    largest = stats[order[0], cv2.CC_STAT_AREA]
    big = [i for i in order if stats[i, cv2.CC_STAT_AREA] >= 0.3 * largest]
    # 目标：用户点了哪块就取哪块，否则取最大块
    target = order[0]
    if point is not None:
        px, py = point
        if 0 <= py < h and 0 <= px < w and labels[py, px] > 0:
            target = labels[py, px]
    # 保留目标块以及与其相近的小部件（如鞋的另一只、包带），丢弃远处碎块
    keep = np.zeros_like(binary)
    keep[labels == target] = 255
    if len(big) > 1:
        for i in big:
            if i != target and stats[i, cv2.CC_STAT_AREA] >= 0.6 * stats[target, cv2.CC_STAT_AREA]:
                # 两块大小相近：可能是一双鞋，也可能是两件衣物；都保留并上报候选数
                keep[labels == i] = 255
    keep = _fill_holes(keep)
    soft = cv2.GaussianBlur(keep, (0, 0), sigmaX=max(1.0, min(h, w) / 600))
    return soft, len(big)


# ---------------------------------------------------------------- 传统兜底
def _background_model(lab: np.ndarray, border: int, min_share: float) -> np.ndarray:
    """取图像四周像素做 k-means，最大簇视为背景色。"""
    strips = np.concatenate(
        [
            lab[:border].reshape(-1, 3),
            lab[-border:].reshape(-1, 3),
            lab[:, :border].reshape(-1, 3),
            lab[:, -border:].reshape(-1, 3),
        ]
    ).astype(np.float32)
    k = 4
    _, labels, centers = cv2.kmeans(
        strips, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0), 2,
        cv2.KMEANS_PP_CENTERS,
    )
    counts = np.bincount(labels.ravel(), minlength=k)
    # 占比超过 min_share 的簇都视作背景（光斑/阴影会形成多种背景色）
    return centers[counts >= min_share * counts.sum()]


def coarse_mask(bgr: np.ndarray, min_share: float = 0.08) -> np.ndarray:
    """颜色 + 边缘的粗分割。min_share 越小，越多边缘颜色被视为背景。"""
    h, w = bgr.shape[:2]
    lab = cv2.cvtColor(cv2.GaussianBlur(bgr, (5, 5), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    border = max(4, int(min(h, w) * 0.03))
    bg_centers = _background_model(lab, border, min_share)
    weight = np.array([0.45, 1.0, 1.0], np.float32)  # 降低亮度权重，减少阴影误检
    dists = [np.sqrt((((lab - c) * weight) ** 2).sum(axis=2)) for c in bg_centers]
    dist = np.min(dists, axis=0)
    dist8 = cv2.normalize(dist, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    thr, _ = cv2.threshold(dist8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    thr = max(thr, 18)
    color_fg = (dist8 > thr).astype(np.uint8) * 255

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 40, 120)
    edges = cv2.dilate(edges, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    combined = cv2.bitwise_or(color_fg, cv2.bitwise_and(edges, cv2.dilate(color_fg, np.ones((15, 15), np.uint8))))
    combined = cv2.morphologyEx(combined, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8), iterations=2)
    return _fill_holes(combined)


def best_coarse_mask(bgr: np.ndarray) -> np.ndarray:
    """在两种背景建模强度下各做一次粗分割，取贴边最少、面积更紧凑者。"""
    from .quality import border_touch_ratio

    best, best_key = None, None
    for share in (0.08, 0.2):
        m = coarse_mask(bgr, share)
        key = (round(border_touch_ratio(m), 2), float((m > 0).mean()))
        if (m > 0).mean() > 0.005 and (best_key is None or key < best_key):
            best, best_key = m, key
    return best if best is not None else coarse_mask(bgr)


def grabcut_segment(bgr: np.ndarray, box: Optional[Box] = None, point: Optional[Point] = None) -> np.ndarray:
    """返回原图分辨率的二值蒙版。"""
    small, scale = resize_long(bgr, 640)
    sh, sw = small.shape[:2]
    gc_mask = np.full((sh, sw), cv2.GC_PR_BGD, np.uint8)
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)

    if box is not None:
        x0, y0, x1, y1 = [int(round(v * scale)) for v in box]
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(sw - 1, x1), min(sh - 1, y1)
        if x1 - x0 < 8 or y1 - y0 < 8:
            raise ValueError("框选区域过小")
        cv2.grabCut(small, gc_mask, (x0, y0, x1 - x0, y1 - y0), bgd, fgd, 5, cv2.GC_INIT_WITH_RECT)
    else:
        coarse = best_coarse_mask(small)
        if (coarse > 0).mean() < 0.005:
            raise ValueError("未检出衣物主体")
        sure_fg = cv2.erode(coarse, np.ones((15, 15), np.uint8), iterations=2)
        maybe_bg = cv2.dilate(coarse, np.ones((15, 15), np.uint8), iterations=2)
        gc_mask[coarse > 0] = cv2.GC_PR_FGD
        gc_mask[sure_fg > 0] = cv2.GC_FGD
        gc_mask[maybe_bg == 0] = cv2.GC_BGD
        if (gc_mask == cv2.GC_FGD).sum() == 0:
            gc_mask[coarse > 0] = cv2.GC_FGD
        if point is not None:
            cv2.circle(gc_mask, (int(point[0] * scale), int(point[1] * scale)), 6, cv2.GC_FGD, -1)
        try:
            cv2.grabCut(small, gc_mask, None, bgd, fgd, 4, cv2.GC_INIT_WITH_MASK)
        except cv2.error:
            log.warning("GrabCut 精修失败，使用粗分割结果")
    binary = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    h, w = bgr.shape[:2]
    return cv2.resize(binary, (w, h), interpolation=cv2.INTER_LINEAR)


# ---------------------------------------------------------------- 深度模型后端（可选）
_sam_predictor = None
_rembg_session = None


def sam_available() -> bool:
    s = get_settings()
    if not s.sam_checkpoint:
        return False
    try:
        import segment_anything  # noqa: F401
    except ImportError:
        return False
    return True


def _sam_segment(bgr: np.ndarray, box: Optional[Box], point: Optional[Point]) -> np.ndarray:
    global _sam_predictor
    from segment_anything import SamPredictor, sam_model_registry

    s = get_settings()
    if _sam_predictor is None:
        sam = sam_model_registry[s.sam_model_type](checkpoint=s.sam_checkpoint)
        _sam_predictor = SamPredictor(sam)
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    _sam_predictor.set_image(rgb)
    if box is None and point is None:
        # 无提示：以粗分割外接框作为自动提示
        coarse = best_coarse_mask(resize_long(bgr, 640)[0])
        ys, xs = np.where(coarse > 0)
        if len(xs) == 0:
            raise ValueError("未检出衣物主体")
        sc = max(bgr.shape[:2]) / max(coarse.shape[:2])
        box = (int(xs.min() * sc), int(ys.min() * sc), int(xs.max() * sc), int(ys.max() * sc))
    kwargs = {"multimask_output": True}
    if box is not None:
        kwargs["box"] = np.array(box)
    if point is not None:
        kwargs["point_coords"] = np.array([point])
        kwargs["point_labels"] = np.array([1])
    masks, scores, _ = _sam_predictor.predict(**kwargs)
    return (masks[int(np.argmax(scores))] * 255).astype(np.uint8)


def rembg_available() -> bool:
    try:
        import rembg  # noqa: F401
    except ImportError:
        return False
    return True


def _rembg_segment(bgr: np.ndarray) -> np.ndarray:
    global _rembg_session
    from PIL import Image
    from rembg import new_session, remove

    if _rembg_session is None:
        _rembg_session = new_session("u2net")
    rgb = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    out = remove(rgb, session=_rembg_session, only_mask=True)
    return np.asarray(out.convert("L"))


def available_backends() -> List[str]:
    s = get_settings()
    order: Sequence[str]
    if s.segmenter == "auto":
        order = ("sam", "rembg", "grabcut")
    else:
        order = (s.segmenter, "grabcut")
    out = []
    for b in order:
        if b == "sam" and not sam_available():
            continue
        if b == "rembg" and not rembg_available():
            continue
        if b not in out:
            out.append(b)
    return out


def _normalize_for_segmentation(bgr: np.ndarray) -> np.ndarray:
    """偏暗图片先做伽马校正，仅用于分割，不改变存档图像。"""
    mean = float(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).mean())
    if mean >= 100 or mean <= 1:
        return bgr
    gamma = float(np.log(140 / 255.0) / np.log(mean / 255.0))
    lut = np.clip(((np.arange(256) / 255.0) ** gamma) * 255.0, 0, 255).astype(np.uint8)
    return cv2.LUT(bgr, lut)


def segment(bgr: np.ndarray, box: Optional[Box] = None, point: Optional[Point] = None) -> SegmentationResult:
    notes: List[str] = []
    raw_bgr = bgr
    bgr = _normalize_for_segmentation(bgr)  # 伽马校正只帮助传统方法；深度模型直接用原图
    for backend in available_backends():
        try:
            if backend == "sam":
                raw = _sam_segment(raw_bgr, box, point)
            elif backend == "rembg":
                if box is not None:
                    continue  # rembg 不支持提示，交给 GrabCut 处理框选
                raw = _rembg_segment(raw_bgr)
            else:
                raw = grabcut_segment(bgr, box, point)
            mask, candidates = postprocess(raw, point)
            if (mask > 127).mean() < 0.002:
                raise ValueError("分割结果为空")
            method = f"{backend}+box" if box is not None else backend
            if candidates > 1:
                notes.append(f"检出 {candidates} 个衣物候选，已保留最显著的主体；如不正确请框选目标后重新分割")
            return SegmentationResult(mask=mask, method=method, candidates=candidates, notes=notes)
        except Exception as e:  # noqa: BLE001  任一后端失败均降级
            log.warning("分割后端 %s 失败：%s", backend, e)
            notes.append(f"{backend} 分割失败（{e}），已降级")
    # 全部失败：返回全图蒙版，由质量判定提示手动框选
    h, w = bgr.shape[:2]
    full = np.full((h, w), 255, np.uint8)
    notes.append("自动分割不可用，请手动框选衣物区域")
    return SegmentationResult(mask=full, method="none", candidates=0, notes=notes)
