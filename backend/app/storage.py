"""图片文件存储：每个用户一个受控目录，路径不对外暴露（4.3 / NFR-03）。

开发期为本地目录；部署期可替换为对象存储，只需实现同名函数。
"""
from __future__ import annotations

import io
import shutil
import uuid
from pathlib import Path
from typing import Optional

from PIL import Image

from .config import get_settings

IMAGE_KINDS = ("original", "cutout", "enhanced", "mask", "thumb")


def _root() -> Path:
    return get_settings().storage_path.resolve()


def user_dir(user_id: int) -> Path:
    d = _root() / f"u{int(user_id)}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def resolve(rel_path: Optional[str]) -> Optional[Path]:
    """把数据库中的相对路径解析为绝对路径，并防止目录穿越。"""
    if not rel_path:
        return None
    root = _root()
    p = (root / rel_path).resolve()
    if root not in p.parents:
        return None
    return p


def new_stem() -> str:
    return uuid.uuid4().hex


def save_image(user_id: int, stem: str, kind: str, img: Image.Image) -> str:
    """保存图片并返回相对路径。带透明通道的用 PNG，其余用高质量 JPEG。"""
    d = user_dir(user_id)
    if kind == "mask":
        name, fmt, kw = f"{stem}_mask.png", "PNG", {}
        img = img.convert("L")
    elif img.mode in ("RGBA", "LA"):
        name, fmt, kw = f"{stem}_{kind}.png", "PNG", {"optimize": True}
    else:
        name, fmt, kw = f"{stem}_{kind}.jpg", "JPEG", {"quality": 92}
        img = img.convert("RGB")
    path = d / name
    img.save(path, fmt, **kw)
    return str(path.relative_to(_root()))


def make_thumbnail(img: Image.Image, size: int = 384) -> Image.Image:
    """正方形缩略图：透明底衣物居中放在浅色画布上，使网格观感一致。"""
    im = img.copy()
    im.thumbnail((size, size), Image.LANCZOS)
    canvas = Image.new("RGB", (size, size), (246, 245, 242))
    x, y = (size - im.width) // 2, (size - im.height) // 2
    if im.mode == "RGBA":
        canvas.paste(im, (x, y), im)
    else:
        canvas.paste(im.convert("RGB"), (x, y))
    return canvas


def delete_file(rel_path: Optional[str]) -> None:
    p = resolve(rel_path)
    if p is not None and p.exists():
        p.unlink()


def delete_user_dir(user_id: int) -> None:
    d = _root() / f"u{int(user_id)}"
    if d.exists():
        shutil.rmtree(d)


def read_bytes(rel_path: Optional[str]) -> Optional[bytes]:
    p = resolve(rel_path)
    if p is None or not p.exists():
        return None
    return p.read_bytes()


def load_image(rel_path: Optional[str]) -> Optional[Image.Image]:
    data = read_bytes(rel_path)
    if data is None:
        return None
    im = Image.open(io.BytesIO(data))
    im.load()
    return im
