import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

_TMP = Path(tempfile.mkdtemp(prefix="wardrobe-test-"))
os.environ["WARDROBE_DATABASE_URL"] = f"sqlite:///{_TMP / 'test.db'}"
os.environ["WARDROBE_STORAGE_DIR"] = str(_TMP / "storage")
os.environ["WARDROBE_SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-hs256"
os.environ["WARDROBE_LOG_LEVEL"] = "WARNING"
os.environ["WARDROBE_RECOGNIZER"] = "local"  # 测试不访问外部 API；AI 识别用替身单独测试
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("DEEPSEEK_API_KEY", None)
os.environ["WARDROBE_IMAGEGEN"] = "off"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.pipeline.runner import runner  # noqa: E402

TSHIRT = [(250, 150), (350, 120), (450, 120), (550, 150), (680, 280), (600, 350), (560, 310),
          (560, 650), (240, 650), (240, 310), (200, 350), (120, 280)]


def garment_image(color=(200, 40, 50), bg=(232, 230, 226), size=800, shift=(0, 0), stripes=True) -> Image.Image:
    """合成一件 T 恤平铺照：纯色背景 + 带条纹纹理的衣物。"""
    rng = np.random.default_rng(1)
    img = Image.new("RGB", (size, size), bg)
    d = ImageDraw.Draw(img)
    poly = [(x * size / 800 + shift[0], y * size / 800 + shift[1]) for x, y in TSHIRT]
    d.polygon(poly, fill=color)
    if stripes:
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).polygon(poly, fill=255)
        stripe = Image.new("RGB", (size, size), tuple(max(0, c - 45) for c in color))
        sm = Image.new("L", (size, size), 0)
        sd = ImageDraw.Draw(sm)
        for y in range(0, size, 28):
            sd.rectangle([0, y, size, y + 7], fill=255)
        img.paste(stripe, (0, 0), Image.fromarray(np.minimum(np.asarray(sm), np.asarray(mask))))
    arr = np.asarray(img).astype(np.int16) + rng.normal(0, 2.0, (size, size, 3)).astype(np.int16)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def degrade(img: Image.Image) -> Image.Image:
    """偏暗偏糊：缩小、模糊、压暗、加噪。"""
    small = img.resize((420, 420)).filter(ImageFilter.GaussianBlur(2.5))
    arr = np.asarray(small).astype(np.float32) * 0.42
    arr += np.random.default_rng(2).normal(0, 5, arr.shape)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def to_bytes(img: Image.Image, fmt="JPEG") -> bytes:
    buf = io.BytesIO()
    img.save(buf, fmt, quality=95) if fmt == "JPEG" else img.save(buf, fmt)
    return buf.getvalue()


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c
    shutil.rmtree(_TMP, ignore_errors=True)


_counter = {"n": 0}


@pytest.fixture
def user(client):
    """注册一个新用户，返回 (headers, email, password)。"""
    _counter["n"] += 1
    email, pw = f"user{_counter['n']}@example.com", "s3cret-pass"
    r = client.post("/auth/register", json={"email": email, "password": pw})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, email, pw


def wait_jobs(timeout=120):
    assert runner.wait_idle(timeout), "处理任务超时"


def upload(client, headers, img_bytes, name="a.jpg", **form):
    r = client.post("/clothes/upload", headers=headers, files=[("files", (name, img_bytes, "image/jpeg"))], data=form)
    assert r.status_code == 202, r.text
    return r.json()["accepted"][0]
