"""接收与校验（流水线第 1 步）及通用图像工具。"""
from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from ..config import get_settings

Image.MAX_IMAGE_PIXELS = 60_000_000  # 防止解压炸弹


class ImageValidationError(ValueError):
    """格式或尺寸不合规（表6：拒绝并提示）。"""


@dataclass
class NormalizedImage:
    image: Image.Image  # RGB，最长边 <= max_image_side
    original_format: str
    original_size: Tuple[int, int]


def validate_and_normalize(data: bytes) -> NormalizedImage:
    s = get_settings()
    if not data:
        raise ImageValidationError("文件为空")
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise ImageValidationError(f"文件超过 {s.max_upload_mb:g} MB 上限")
    try:
        im = Image.open(io.BytesIO(data))
        fmt = (im.format or "").upper()
        im.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ImageValidationError("无法识别的图片文件") from e
    if fmt not in s.allowed_formats:
        raise ImageValidationError(f"不支持的图片格式 {fmt or '未知'}，请上传 JPEG/PNG/WEBP")
    size = im.size
    if min(size) < s.min_image_side:
        raise ImageValidationError(f"图片过小（最短边需 ≥ {s.min_image_side}px）")

    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im)
    im = im.convert("RGB")
    if max(im.size) > s.max_image_side:
        im.thumbnail((s.max_image_side, s.max_image_side), Image.LANCZOS)
    return NormalizedImage(im, fmt, size)


def pil_to_bgr(im: Image.Image) -> np.ndarray:
    return cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2BGR)


def bgr_to_pil(arr: np.ndarray) -> Image.Image:
    return Image.fromarray(cv2.cvtColor(arr, cv2.COLOR_BGR2RGB))


def resize_long(arr: np.ndarray, long_side: int, interp=cv2.INTER_AREA) -> Tuple[np.ndarray, float]:
    h, w = arr.shape[:2]
    scale = long_side / max(h, w)
    if scale >= 1:
        return arr, 1.0
    return cv2.resize(arr, (int(round(w * scale)), int(round(h * scale))), interpolation=interp), scale


def compose_rgba(bgr: np.ndarray, alpha: np.ndarray) -> Image.Image:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    return Image.fromarray(np.dstack([rgb, alpha.astype(np.uint8)]), "RGBA")


def mask_bbox(mask: np.ndarray, pad_ratio: float = 0.0) -> Tuple[int, int, int, int]:
    ys, xs = np.where(mask > 127)
    if len(xs) == 0:
        h, w = mask.shape[:2]
        return 0, 0, w, h
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    h, w = mask.shape[:2]
    px, py = int((x1 - x0) * pad_ratio), int((y1 - y0) * pad_ratio)
    return max(0, x0 - px), max(0, y0 - py), min(w, x1 + px), min(h, y1 + py)
