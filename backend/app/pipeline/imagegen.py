"""商品图生成：把穿搭照里截下的一件单品，重新生成为一张干净的白底商品图。

照片里的单品常被手、包带、头发、其他衣物挡住，直接抠图会缺块、边缘发虚。这里调用图像编辑模型，
参照照片局部"重画"出这件单品的完整平铺图：

- ``ark``：火山方舟 Doubao-Seedream（``/images/generations``，参考图 + 提示词）
- ``dashscope``：阿里云百炼千问图像编辑 Qwen-Image-Edit（``/services/aigc/multimodal-generation/generation``）
- ``modelscope``：魔搭 API-Inference 上的开源 Qwen-Image-Edit-2511（提交异步任务，再轮询 ``/tasks/{id}``）

生成图是 AI 根据照片推测出来的，被挡住的部分、背面细节不一定与实物一致。因此入库时
**照片里的真实局部一并保存**（``Clothes.source_image``），界面上明确标注"AI 生成的商品图"。

任何失败都抛出 ``ImageGenError``，调用方退回到直接抠图的结果。
"""
from __future__ import annotations

import base64
import io
import logging
import threading
import time
from typing import List, Optional, Sequence, Tuple

import httpx
from PIL import Image

from ..config import get_settings
from ..vocab import CATEGORIES

log = logging.getLogger(__name__)

MAX_INPUT_SIDE = 1536
MIN_INPUT_SIDE = 384  # 两家接口都要求参考图不能太小


class ImageGenError(RuntimeError):
    pass


def backends() -> List[str]:
    """按顺序尝试的服务。auto：免费的魔搭在前，付费服务只在前一个失败时才用，省钱。"""
    s = get_settings()
    if s.imagegen == "off":
        return []
    if s.imagegen != "auto":
        return [s.imagegen]
    keys = {"modelscope": s.modelscope_api_key, "ark": s.ark_api_key, "dashscope": s.dashscope_api_key}
    return [b for b in ("modelscope", "ark", "dashscope") if keys[b]]


def backend() -> Optional[str]:
    bs = backends()
    return bs[0] if bs else None


def _model(b: Optional[str] = None) -> str:
    s = get_settings()
    return {"ark": s.ark_image_model, "dashscope": s.dashscope_image_model,
            "modelscope": s.modelscope_image_model}.get(b or backend() or "", "")


def is_configured() -> bool:
    return backend() is not None


def status() -> str:
    bs = backends()
    if bs:
        return " → ".join(f"{b}:{_model(b)}" for b in bs)
    return "off（未配置 ARK_API_KEY、DASHSCOPE_API_KEY 或 MODELSCOPE_API_KEY，拆分结果为直接抠图）"


_EXTRA = {
    "shoes": "一双鞋并排摆放，鞋头朝前，略带侧面角度。",
    "accessory": "如果是耳环、袜子等成对的单品，成对摆放；袜子只画袜子本身，不要画鞋。",
    "bag": "包身正面朝前，背带或提手自然摆放。",
    "dress": "完整展示从领口到裙摆的整条裙子。",
    "pants": "完整展示从腰头到裤脚的整条裤子，两条裤腿平行摆放。",
    "skirt": "完整展示从腰头到裙摆的整条裙子。",
}


def build_prompt(description: str, category: Optional[str], others: Sequence[str] = ()) -> str:
    """others：同一张照片里的其他单品。明确告诉模型不要画进来，也不要借用它们的图案——
    参考局部里常带着相邻的单品（袜子旁边的鞋、上衣下面的裙子），不说清楚时模型容易把两者混在一起。"""
    cat = CATEGORIES.get(category or "", "单品")
    what = description or cat
    others = [o for o in others if o and o != what][:8]
    avoid = (
        f"照片里还有{'、'.join(f'「{o}」' for o in others)}，这些都不要画出来，也不要把它们的颜色或图案用到这件{cat}上。"
        if others else ""
    )
    return (
        f"把这张照片里的「{what}」单独提取出来，生成一张电商商品图。"
        f"画面里只能有这一件{cat}，去掉人物、皮肤、头发和其他所有衣物、鞋包、配饰。"
        + avoid
        + "严格按照片还原：颜色、图案、面料质感、版型、长短、领口和细节都与照片一致，不要改款，不要添加照片里没有的装饰。"
        "正面平铺或自然展开，完整展示整件单品，被遮挡的部分按同一款式合理补全。"
        + _EXTRA.get(category or "", "")
        + "纯白色背景，柔和均匀的影棚光，单品居中并占画面约八成，不要文字和水印。"
    )


def fit_square(img: Image.Image, margin: float = 0.08, size: int = 1024) -> Image.Image:
    """裁掉生成图四周多余的白边，把单品居中放进正方形白底，避免单品在格子里显得很小。"""
    import numpy as np

    rgb = np.asarray(img.convert("RGB")).astype(np.int16)
    fg = (255 - rgb.min(axis=2)) > 24  # 明显不是白色的像素
    ys, xs = np.nonzero(fg)
    if len(xs) < 50:
        return img.convert("RGB")
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    crop = img.convert("RGB").crop((int(x0), int(y0), int(x1), int(y1)))
    side = int(max(crop.size) / (1 - 2 * margin))
    canvas = Image.new("RGB", (side, side), "white")
    canvas.paste(crop, ((side - crop.width) // 2, (side - crop.height) // 2))
    return canvas.resize((size, size), Image.LANCZOS) if side != size else canvas


def _encode(img: Image.Image) -> str:
    img = img.convert("RGB")
    w, h = img.size
    scale = min(1.0, MAX_INPUT_SIDE / max(w, h))
    if min(w, h) * scale < MIN_INPUT_SIDE:
        scale = MIN_INPUT_SIDE / min(w, h)
    if scale != 1.0:
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    return "data:image/jpeg;base64," + base64.standard_b64encode(buf.getvalue()).decode("ascii")


def _error_detail(r: httpx.Response) -> str:
    try:
        j = r.json()
    except Exception:  # noqa: BLE001
        return ""
    if not isinstance(j, dict):
        return ""
    err = next((j[k] for k in ("error", "errors") if isinstance(j.get(k), dict)), {})
    return str(err.get("message") or j.get("message") or err.get("code") or j.get("code") or "")[:300]


def _download(client: httpx.Client, url: str) -> Image.Image:
    r = client.get(url)
    if r.status_code != 200:
        raise ImageGenError(f"下载生成图失败（{r.status_code}）")
    return _open(r.content)


def _open(data: bytes) -> Image.Image:
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as e:  # noqa: BLE001
        raise ImageGenError("生成结果不是有效的图片") from e
    return img.convert("RGB")


def _generate_ark(client: httpx.Client, image_uri: str, prompt: str) -> Image.Image:
    s = get_settings()
    body = {
        "model": s.ark_image_model,
        "prompt": prompt,
        "image": image_uri,
        "size": s.ark_image_size,
        "response_format": "b64_json",
        "watermark": False,
    }
    r = client.post(f"{s.ark_base_url.rstrip('/')}/images/generations", json=body,
                    headers={"Authorization": f"Bearer {s.ark_api_key}"})
    if r.status_code in (401, 403):
        raise ImageGenError("火山方舟 API 密钥无效，或未开通该图片生成模型")
    if r.status_code != 200:
        raise ImageGenError(f"火山方舟 API 返回错误 {r.status_code} {_error_detail(r)}".strip())
    data = (r.json().get("data") or [])
    if not data:
        raise ImageGenError("火山方舟没有返回图片")
    item = data[0]
    if item.get("b64_json"):
        return _open(base64.b64decode(item["b64_json"]))
    if item.get("url"):
        return _download(client, item["url"])
    raise ImageGenError(f"火山方舟没有返回图片：{item.get('error') or ''}".strip("："))


def _generate_dashscope(client: httpx.Client, image_uri: str, prompt: str) -> Image.Image:
    s = get_settings()
    body = {
        "model": s.dashscope_image_model,
        "input": {"messages": [{"role": "user", "content": [{"image": image_uri}, {"text": prompt}]}]},
        "parameters": {"n": 1, "watermark": False, "prompt_extend": False},
    }
    r = client.post(f"{s.dashscope_base_url.rstrip('/')}/services/aigc/multimodal-generation/generation",
                    json=body, headers={"Authorization": f"Bearer {s.dashscope_api_key}"})
    if r.status_code in (401, 403):
        raise ImageGenError("阿里云百炼 API 密钥无效，或未开通该图像编辑模型")
    if r.status_code != 200:
        raise ImageGenError(f"阿里云百炼 API 返回错误 {r.status_code} {_error_detail(r)}".strip())
    try:
        content = r.json()["output"]["choices"][0]["message"]["content"]
        url = next(c["image"] for c in content if c.get("image"))
    except (KeyError, IndexError, TypeError, StopIteration) as e:
        raise ImageGenError("阿里云百炼没有返回图片") from e
    return _download(client, url)


def _generate_modelscope(client: httpx.Client, image_uri: str, prompt: str, wait: Optional[float] = None) -> Image.Image:
    s = get_settings()
    base = s.modelscope_base_url.rstrip("/")
    auth = {"Authorization": f"Bearer {s.modelscope_api_key}"}
    r = client.post(f"{base}/images/generations",
                    json={"model": s.modelscope_image_model, "prompt": prompt, "image_url": [image_uri]},
                    headers={**auth, "X-ModelScope-Async-Mode": "true"})
    if r.status_code in (401, 403):
        detail = _error_detail(r) or r.text[:300]
        log.warning("魔搭 API 拒绝（%s）：%s", r.status_code, detail)
        raise ImageGenError(f"魔搭 API 密钥无效，或账号未绑定阿里云、未开通 API-Inference（{r.status_code} {detail}）")
    if r.status_code == 429:
        raise ImageGenError("魔搭今日免费额度已用完或请求过于频繁")
    if r.status_code != 200:
        raise ImageGenError(f"魔搭 API 返回错误 {r.status_code} {_error_detail(r)}".strip())
    task_id = r.json().get("task_id")
    if not task_id:
        raise ImageGenError("魔搭没有返回任务编号")
    deadline = time.monotonic() + (wait or s.modelscope_wait_seconds)
    while True:
        p = client.get(f"{base}/tasks/{task_id}", headers={**auth, "X-ModelScope-Task-Type": "image_generation"})
        if p.status_code != 200:
            raise ImageGenError(f"魔搭 API 返回错误 {p.status_code} {_error_detail(p)}".strip())
        j = p.json()
        st = j.get("task_status")
        if st == "SUCCEED":
            imgs = j.get("output_images") or []
            if not imgs:
                raise ImageGenError("魔搭没有返回图片")
            return _download(client, imgs[0])
        if st == "FAILED":
            err = j.get("errors") if isinstance(j.get("errors"), dict) else {}
            raise ImageGenError(f"魔搭生成失败 {err.get('message') or err.get('code') or ''}".strip())
        if time.monotonic() > deadline:
            raise ImageGenError("生成商品图超时")
        time.sleep(3)


_limits: dict = {}
_limits_lock = threading.Lock()


def _limit(b: str) -> Optional[threading.BoundedSemaphore]:
    n = get_settings().modelscope_concurrency if b == "modelscope" else 0
    if n <= 0:
        return None
    with _limits_lock:
        if b not in _limits:
            _limits[b] = threading.BoundedSemaphore(n)
        return _limits[b]


def generate(photo_crop: Image.Image, description: str, category: Optional[str],
             others: Sequence[str] = ()) -> Tuple[Image.Image, str]:
    """返回 (白底商品图, 生成方式标识)。按 backends() 的顺序尝试，全部失败时抛最后一个 ImageGenError。"""
    bs = backends()
    if not bs:
        raise ImageGenError("未配置商品图生成服务")
    prompt = build_prompt(description, category, others)
    uri = _encode(photo_crop)
    last: Optional[ImageGenError] = None
    for n, b in enumerate(bs):
        has_next = n < len(bs) - 1
        try:
            return fit_square(_call(b, uri, prompt, has_next)), f"ai:{b}:{_model(b)}"
        except ImageGenError as e:
            last = e
            if has_next:
                log.info("商品图生成：%s 失败（%s），改用 %s", b, e, bs[n + 1])
    assert last is not None
    raise last


def _call(b: str, uri: str, prompt: str, has_next: bool) -> Image.Image:
    s = get_settings()
    try:
        with httpx.Client(timeout=s.imagegen_timeout_seconds) as client:
            if b == "modelscope":
                # 后面还有付费服务兜底时，免费队列不必等太久
                wait = s.modelscope_fallback_wait_seconds if has_next else None
                fn = lambda: _generate_modelscope(client, uri, prompt, wait)  # noqa: E731
            else:
                fn = lambda: {"ark": _generate_ark, "dashscope": _generate_dashscope}[b](client, uri, prompt)  # noqa: E731
            sem = _limit(b)
            if sem is None:
                return fn()
            with sem:
                return fn()
    except httpx.TimeoutException as e:
        raise ImageGenError("生成商品图超时") from e
    except httpx.HTTPError as e:
        log.warning("商品图生成服务连接失败：%r", e)
        raise ImageGenError(f"无法连接商品图生成服务（{type(e).__name__}）") from e
