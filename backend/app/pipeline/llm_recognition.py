"""基于视觉大模型的属性识别（FR-06 的 AI 识别后端）：Claude 或 DeepSeek。

只把**去背景后的衣物抠图**（白底、长边 768px 的 JPEG）发送给 Anthropic API，
原图和背景不会离开服务器。模型按固定词表返回类别 / 颜色 / 季节及各自置信度，
输出用结构化输出（JSON Schema）约束，不会出现词表外的取值。

任何失败（未配置密钥、网络错误、超时、拒答、非衣物）都抛出 ``LLMRecognitionError``，
由 ``recognition.recognize`` 退回本地算法，不阻断入库。
"""
from __future__ import annotations

import base64
import logging
import os
from typing import Dict, Literal, Optional, get_args

import cv2
import numpy as np
from pydantic import BaseModel, Field

from ..config import get_settings
from ..vocab import CATEGORIES, COLOR_NAMES, PALETTE, SEASONS

log = logging.getLogger(__name__)

MAX_SIDE = 768

CategoryKey = Literal["top", "pants", "skirt", "outerwear", "dress", "shoes", "bag", "accessory"]
ColorKey = Literal[
    "black", "white", "gray", "beige", "khaki", "brown", "red", "burgundy", "pink",
    "orange", "yellow", "green", "olive", "blue", "navy", "lightblue", "purple",
]
SeasonKey = Literal["spring", "summer", "autumn", "winter", "all"]
# 结构化输出的枚举必须与系统词表一致
assert set(get_args(CategoryKey)) == set(CATEGORIES)
assert set(get_args(ColorKey)) == set(PALETTE)
assert set(get_args(SeasonKey)) == set(SEASONS)


class GarmentLabels(BaseModel):
    is_clothing: bool = Field(description="图中是否为一件衣物、鞋或包等穿戴单品")
    category: CategoryKey
    category_confidence: float = Field(description="0 到 1")
    color: ColorKey = Field(description="面积最大的主色")
    color_confidence: float = Field(description="0 到 1")
    season: SeasonKey
    season_confidence: float = Field(description="0 到 1")
    description: str = Field(description="不超过 20 字的中文描述，例如：白色短袖棉质 T 恤")
    description_en: str = Field(default="", description="同一描述的简短英文版本，例如：White cotton short-sleeve T-shirt")


class LLMRecognitionError(RuntimeError):
    pass


def _vocab_text() -> str:
    cats = "、".join(f"{k}={v}" for k, v in CATEGORIES.items())
    cols = "、".join(f"{k}={COLOR_NAMES[k]} RGB{PALETTE[k]}" for k in PALETTE)
    seas = "、".join(f"{k}={v}" for k, v in SEASONS.items())
    return f"类别：{cats}\n颜色：{cols}\n季节：{seas}"


SYSTEM_PROMPT = (
    "你是数字衣橱应用里的衣物标注模块。输入是一张已去除背景、放在白底上的单件衣物照片。"
    "请从给定词表中为它选择类别、主色和适穿季节，并为每项给出 0 到 1 的置信度。\n\n"
    + _vocab_text()
    + "\n\n规则：\n"
    "- 白色是抠图后补的背景，不是衣物颜色；主色按衣物本身面积最大的颜色判断。\n"
    "- 帽子、围巾、腰带、首饰、眼镜等归为 accessory；风衣、夹克、大衣、羽绒服归为 outerwear；"
    "衬衫、T 恤、毛衣、卫衣归为 top；短裤也算 pants。\n"
    "- 季节按面料厚薄和款式判断；四季都能穿（如鞋、包、牛仔裤）选 all。\n"
    "- 看不清、被遮挡或不确定时降低置信度，不要猜一个高分。图中不是穿戴单品时 is_clothing 设为 false。"
)


def backend() -> Optional[str]:
    """当前启用的 AI 后端：'claude' / 'deepseek' / None（本地算法）。"""
    s = get_settings()
    if s.recognizer == "local":
        return None
    if s.recognizer in ("claude", "deepseek"):
        return s.recognizer
    if s.anthropic_api_key or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return "claude"
    if s.deepseek_api_key:
        return "deepseek"
    return None


def is_configured() -> bool:
    return backend() is not None


def status() -> str:
    """当前生效的识别后端，用于启动日志与 /meta。"""
    s = get_settings()
    b = backend()
    if b == "claude":
        msg = f"claude:{s.claude_model}"
        if s.anthropic_api_key and not s.anthropic_api_key.startswith("sk-ant-"):
            msg += "（警告：ANTHROPIC_API_KEY 不像 Anthropic 的密钥；DeepSeek 密钥请写成 DEEPSEEK_API_KEY=...）"
        return msg
    if b == "deepseek":
        return f"deepseek:{s.deepseek_model}"
    if s.recognizer == "auto":
        return "local（未检测到 ANTHROPIC_API_KEY 或 DEEPSEEK_API_KEY）"
    return "local"


def _encode_cutout(bgr: np.ndarray, mask: np.ndarray) -> str:
    alpha = (mask.astype(np.float32) / 255.0)[..., None]
    img = (bgr.astype(np.float32) * alpha + 255.0 * (1 - alpha)).astype(np.uint8)
    ys, xs = np.where(mask > 127)
    if len(xs):
        pad = 12
        y0, y1 = max(0, ys.min() - pad), min(img.shape[0], ys.max() + pad + 1)
        x0, x1 = max(0, xs.min() - pad), min(img.shape[1], xs.max() + pad + 1)
        img = img[y0:y1, x0:x1]
    h, w = img.shape[:2]
    scale = MAX_SIDE / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise LLMRecognitionError("图片编码失败")
    return base64.standard_b64encode(buf.tobytes()).decode("ascii")


_client = None


def _get_client():
    global _client
    if _client is None:
        try:
            import anthropic
        except ImportError as e:  # pragma: no cover
            raise LLMRecognitionError("未安装 anthropic SDK") from e
        s = get_settings()
        kwargs = {"api_key": s.anthropic_api_key} if s.anthropic_api_key else {}
        _client = anthropic.Anthropic(timeout=s.claude_timeout_seconds, max_retries=2, **kwargs)
    return _client


def _clamp(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


def recognize(bgr: np.ndarray, mask: np.ndarray) -> Dict:
    """返回 {category, color, season, confidence{...}, description, model, backend}；失败抛 LLMRecognitionError。"""
    if backend() == "deepseek":
        return _recognize_deepseek(bgr, mask)
    return _recognize_claude(bgr, mask)


def _result(labels: GarmentLabels, backend_name: str, model: str, usage: Dict) -> Dict:
    if not labels.is_clothing:
        raise LLMRecognitionError("模型认为图中不是衣物")
    return {
        "category": labels.category,
        "color": labels.color,
        "season": labels.season,
        "confidence": {
            "category": _clamp(labels.category_confidence),
            "color": _clamp(labels.color_confidence),
            "season": _clamp(labels.season_confidence),
        },
        "description": labels.description.strip()[:40],
        "description_en": labels.description_en.strip()[:60],
        "backend": backend_name,
        "model": model,
        "usage": usage,
    }


def _recognize_claude(bgr: np.ndarray, mask: np.ndarray) -> Dict:
    import anthropic

    s = get_settings()
    image_b64 = _encode_cutout(bgr, mask)
    try:
        response = _get_client().beta.messages.parse(
            model=s.claude_model,
            max_tokens=4096,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # 模型因安全策略拒答时，由服务端自动换模型重试
            output_config={"effort": s.claude_effort},
            output_format=GarmentLabels,
            system=SYSTEM_PROMPT,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image_b64}},
                    {"type": "text", "text": "请标注这件衣物。"},
                ],
            }],
        )
    except anthropic.AuthenticationError as e:
        raise LLMRecognitionError("Anthropic API 密钥无效或未配置") from e
    except anthropic.RateLimitError as e:
        raise LLMRecognitionError("Anthropic API 请求过于频繁") from e
    except anthropic.APIStatusError as e:
        raise LLMRecognitionError(f"Anthropic API 返回错误 {e.status_code}") from e
    except anthropic.APIConnectionError as e:
        raise LLMRecognitionError("无法连接 Anthropic API") from e

    if response.stop_reason == "refusal":
        raise LLMRecognitionError("模型拒绝了该请求")
    labels: Optional[GarmentLabels] = response.parsed_output
    if labels is None:
        raise LLMRecognitionError(f"模型未返回有效结果（stop_reason={response.stop_reason}）")
    usage = response.usage
    return _result(labels, "claude", response.model,
                   {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens})


# ---------------------------------------------------------------- DeepSeek（OpenAI 兼容接口）
_JSON_FORMAT = (
    "\n\n只输出一个 json 对象，不要其他文字，字段如下：\n"
    '{"is_clothing": true, "category": "类别键", "category_confidence": 0.9, '
    '"color": "颜色键", "color_confidence": 0.9, "season": "季节键", "season_confidence": 0.8, '
    '"description": "不超过 20 字的中文描述", "description_en": "short English description"}\n'
    "category、color、season 必须使用上面词表中等号左边的英文键。"
)

_openai_client = None


def _get_openai_client():
    global _openai_client
    if _openai_client is None:
        try:
            import openai
        except ImportError as e:  # pragma: no cover
            raise LLMRecognitionError("未安装 openai SDK") from e
        s = get_settings()
        if not s.deepseek_api_key:
            raise LLMRecognitionError("未配置 DEEPSEEK_API_KEY")
        _openai_client = openai.OpenAI(api_key=s.deepseek_api_key, base_url=s.deepseek_base_url,
                                       timeout=s.claude_timeout_seconds, max_retries=2)
    return _openai_client


def _parse_labels(text: str) -> GarmentLabels:
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise LLMRecognitionError("模型没有返回 JSON")
    try:
        return GarmentLabels.model_validate_json(text[start:end + 1])
    except Exception as e:  # noqa: BLE001
        raise LLMRecognitionError(f"模型返回的 JSON 不符合词表：{e}") from e


def _recognize_deepseek(bgr: np.ndarray, mask: np.ndarray) -> Dict:
    import openai

    s = get_settings()
    image_b64 = _encode_cutout(bgr, mask)
    try:
        response = _get_openai_client().chat.completions.create(
            model=s.deepseek_model,
            max_tokens=4096,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT + _JSON_FORMAT},
                {"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                    {"type": "text", "text": "请标注这件衣物，输出 json。"},
                ]},
            ],
        )
    except openai.AuthenticationError as e:
        raise LLMRecognitionError("DeepSeek API 密钥无效") from e
    except openai.RateLimitError as e:
        raise LLMRecognitionError("DeepSeek API 请求过于频繁或余额不足") from e
    except openai.APIStatusError as e:
        detail = ""
        try:
            detail = str(e.response.json().get("error", {}).get("message", ""))[:120]
        except Exception:  # noqa: BLE001
            pass
        raise LLMRecognitionError(f"DeepSeek API 返回错误 {e.status_code} {detail}".strip()) from e
    except openai.APIConnectionError as e:
        raise LLMRecognitionError("无法连接 DeepSeek API") from e

    if not response.choices:
        raise LLMRecognitionError("DeepSeek 没有返回结果")
    labels = _parse_labels(response.choices[0].message.content)
    u = response.usage
    usage = {"input_tokens": getattr(u, "prompt_tokens", None), "output_tokens": getattr(u, "completion_tokens", None)}
    return _result(labels, "deepseek", response.model or s.deepseek_model, usage)
