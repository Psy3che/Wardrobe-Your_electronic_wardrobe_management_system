"""穿搭照 / 平铺图拆分：一张照片 -> 多件单品的蒙版。

两种照片：
- ``outfit``（穿搭照）：人物穿在身上。衣服用 U²-Net 服装解析模型（``u2net_cloth_seg``，
  上装 / 下装 / 连体三类像素标签）取蒙版，可以去掉皮肤和头发；鞋、包、配饰用显著性分割。
- ``flat``（平铺图）：多件单品平放或挂在一起。整图做显著性分割后按连通块拆分。

"图里有哪几件、各在哪里"优先交给视觉大模型（Claude 或 DeepSeek）判断：它返回每件单品的类别、
颜色、描述和外接框，再在框内用上面的模型抠出精确蒙版。未配置 AI 或调用失败时：
穿搭照只能拆出上装 / 下装 / 连体三类；平铺图按连通块拆分。

这里只做"拆"：每件单品的局部原图与蒙版交给常规处理流水线（质量判定、增强、属性识别、入库）。
被手、包带、外套遮住的部分不会凭空补全（与 5.2 "不对残缺图强行生成内容" 一致）。
"""
from __future__ import annotations

import base64
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional, Tuple

import cv2
import numpy as np
from pydantic import BaseModel, Field

from ..vocab import CATEGORIES
from . import llm_recognition as llm
from .llm_recognition import CategoryKey, ColorKey, LLMRecognitionError
from .imaging import resize_long as _resize_long
from .segmentation import _fill_holes, _rembg_segment, grabcut_segment, postprocess, rembg_available

log = logging.getLogger(__name__)

Mode = Literal["outfit", "flat"]
DETECT_SIDE = 1024  # 发给大模型的图片长边
MAX_PIECES = 12

# u2net_cloth_seg 的像素标签
BG, UPPER, LOWER, FULL = 0, 1, 2, 3
CLOTH_CLASSES = {
    "top": (UPPER,),
    "outerwear": (UPPER,),
    "pants": (LOWER,),
    "skirt": (LOWER,),
    "dress": (FULL, UPPER, LOWER),
}


@dataclass
class Piece:
    category: Optional[str]
    category_confidence: float
    mask: np.ndarray  # 与原图同尺寸，uint8 0..255
    box: Tuple[int, int, int, int]  # 蒙版外接框（原图像素）
    color: Optional[str] = None
    description: str = ""
    description_en: str = ""
    source: str = "local"

    def crop_box(self, shape: Tuple[int, int], pad: float = 0.06) -> Tuple[int, int, int, int]:
        h, w = shape
        x0, y0, x1, y1 = self.box
        px, py = int((x1 - x0) * pad) + 4, int((y1 - y0) * pad) + 4
        return max(0, x0 - px), max(0, y0 - py), min(w, x1 + px), min(h, y1 + py)


@dataclass
class ParseResult:
    pieces: List[Piece]
    detector: str  # claude:… / deepseek:… / local
    notes: List[str] = field(default_factory=list)


# ---------------------------------------------------------------- 服装解析模型
_cloth_session = None


def cloth_labels(bgr: np.ndarray) -> Optional[np.ndarray]:
    """每个像素的服装标签（0 背景、1 上装、2 下装、3 连体），与原图同尺寸；模型不可用时返回 None。"""
    global _cloth_session
    if not rembg_available():
        return None
    from PIL import Image
    from rembg import new_session

    if _cloth_session is None:
        _cloth_session = new_session("u2net_cloth_seg")
    h, w = bgr.shape[:2]
    # 补成正方形再缩放，避免拉伸变形
    side = max(h, w)
    canvas = np.full((side, side, 3), 255, np.uint8)
    oy, ox = (side - h) // 2, (side - w) // 2
    canvas[oy:oy + h, ox:ox + w] = bgr
    rgb = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
    out = _cloth_session.inner_session.run(
        None, _cloth_session.normalize(rgb, (0.485, 0.456, 0.406), (0.229, 0.224, 0.225), (768, 768))
    )
    lab = np.argmax(out[0], axis=1)[0].astype(np.uint8)
    lab = cv2.resize(lab, (side, side), interpolation=cv2.INTER_NEAREST)
    return lab[oy:oy + h, ox:ox + w]


def person_box(bgr: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
    """人物所在区域（显著性分割的外接框），用于把小人像放大后再做服装解析。"""
    try:
        m = _rembg_segment(bgr)
    except Exception:  # noqa: BLE001
        return None
    ys, xs = np.where(m > 127)
    if len(xs) < 100:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def _labels_for(bgr: np.ndarray, focus: Optional[Tuple[int, int, int, int]]) -> Optional[np.ndarray]:
    """在人物区域内做服装解析（人在画面里较小时效果更好），结果贴回整图坐标。"""
    h, w = bgr.shape[:2]
    if focus is None:
        return cloth_labels(bgr)
    x0, y0, x1, y1 = focus
    px, py = int((x1 - x0) * 0.08) + 8, int((y1 - y0) * 0.05) + 8
    x0, y0, x1, y1 = max(0, x0 - px), max(0, y0 - py), min(w, x1 + px), min(h, y1 + py)
    sub = cloth_labels(bgr[y0:y1, x0:x1])
    if sub is None:
        return None
    full = np.zeros((h, w), np.uint8)
    full[y0:y1, x0:x1] = sub
    return full


# ---------------------------------------------------------------- 大模型检测
class DetectedPiece(BaseModel):
    category: CategoryKey
    color: ColorKey
    description: str = Field(description="不超过 20 字的中文描述，例如：黑色羊毛长款大衣")
    description_en: str = Field(default="", description="同一描述的简短英文版本")
    box: List[int] = Field(description="紧贴该单品的外接矩形 [x0, y0, x1, y1]，单位为像素，原点在左上角")


class OutfitDetection(BaseModel):
    items: List[DetectedPiece]


def _detect_prompt(mode: Mode, w: int, h: int, normalized: bool = False) -> str:
    what = (
        "输入是一张人物穿搭照。请列出人物身上穿戴的每一件单品"
        if mode == "outfit"
        else "输入是一张把多件衣物、鞋包平铺或挂放在一起的照片。请列出图中的每一件单品"
    )
    return (
        f"你是数字衣橱应用里的单品拆分模块。{what}，用于把它们分别录入衣橱。\n\n"
        + llm._vocab_text()
        + (
            "\n\n规则：\n- 每件单品给出类别、主色、简短描述和外接框 box=[x0, y0, x1, y1]："
            "坐标按图片宽、高归一化到 0–1000 的整数（左上角为 0,0，右下角为 1000,1000），框要紧贴单品。\n"
            if normalized else
            f"\n\n图片宽 {w} 像素、高 {h} 像素。规则：\n"
            "- 每件单品给出类别、主色、简短描述和外接框 box=[x0, y0, x1, y1]（像素坐标，原点在左上角，框要紧贴单品）。\n"
        )
        + "- 一双鞋算一件，框住两只鞋；外套和里面的上衣分别列出；成对的耳环算一件。\n"
        "- 帽子、围巾、腰带、首饰、眼镜等归为 accessory；袜子也归为 accessory。\n"
        "- 不要列出皮肤、头发、手机、饮料、背景里的物品；被遮挡到看不出是什么的单品不要列。\n"
        f"- 最多 {MAX_PIECES} 件。图中没有可拆分的单品时返回空列表。"
    )


def _encode_full(bgr: np.ndarray) -> Tuple[str, float, int, int]:
    h, w = bgr.shape[:2]
    scale = min(1.0, DETECT_SIDE / max(h, w))
    img = cv2.resize(bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA) if scale < 1 else bgr
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise LLMRecognitionError("图片编码失败")
    return base64.standard_b64encode(buf.tobytes()).decode("ascii"), scale, img.shape[1], img.shape[0]


def _parse_detection(text: str) -> OutfitDetection:
    text = (text or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise LLMRecognitionError("模型没有返回 JSON")
    try:
        return OutfitDetection.model_validate_json(text[start:end + 1])
    except Exception as e:  # noqa: BLE001
        raise LLMRecognitionError(f"模型返回的 JSON 不符合要求：{e}") from e


def detect(bgr: np.ndarray, mode: Mode) -> Tuple[List[Dict], str]:
    """调用视觉大模型列出单品。返回 ([{category, color, description, description_en, box(原图像素)}], 模型标识)。"""
    b = llm.backend()
    if b is None:
        raise LLMRecognitionError("未配置 AI 识别")
    image_b64, scale, sw, sh = _encode_full(bgr)
    # 默认要像素坐标；有的视觉模型（如千问 VL）更习惯 0–1000 归一化坐标，可用 WARDROBE_DETECT_COORDS=norm1000 切换
    from ..config import get_settings

    normalized = get_settings().detect_coords == "norm1000"
    prompt = _detect_prompt(mode, sw, sh, normalized)
    if b == "deepseek":
        det, model = _detect_deepseek(image_b64, prompt)
    else:
        det, model = _detect_claude(image_b64, prompt)
    h, w = bgr.shape[:2]
    out = []
    for it in det.items[:MAX_PIECES]:
        if len(it.box) != 4:
            continue
        if normalized:
            x0, y0, x1, y1 = (int(round(v / 1000 * (w if k % 2 == 0 else h))) for k, v in enumerate(it.box))
        else:
            x0, y0, x1, y1 = (int(round(v / scale)) for v in it.box)
        x0, x1 = sorted((max(0, min(w, x0)), max(0, min(w, x1))))
        y0, y1 = sorted((max(0, min(h, y0)), max(0, min(h, y1))))
        if (x1 - x0) < 8 or (y1 - y0) < 8:
            continue
        out.append({"category": it.category, "color": it.color, "description": it.description.strip()[:40],
                    "description_en": it.description_en.strip()[:60], "box": (x0, y0, x1, y1)})
    return out, f"{b}:{model}"


def _detect_claude(image_b64: str, prompt: str) -> Tuple[OutfitDetection, str]:
    import anthropic

    from ..config import get_settings

    s = get_settings()
    try:
        response = llm._get_client().beta.messages.parse(
            model=s.claude_model,
            max_tokens=8192,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": s.claude_effort},
            output_format=OutfitDetection,
            system=prompt,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image_b64}},
                    {"type": "text", "text": "请列出图中的单品。"},
                ],
            }],
        )
    except anthropic.AuthenticationError as e:
        raise LLMRecognitionError("Anthropic API 密钥无效或未配置") from e
    except anthropic.APIStatusError as e:
        raise LLMRecognitionError(f"Anthropic API 返回错误 {e.status_code}") from e
    except anthropic.APIConnectionError as e:
        raise LLMRecognitionError("无法连接 Anthropic API") from e
    if response.stop_reason == "refusal":
        raise LLMRecognitionError("模型拒绝了该请求")
    if response.parsed_output is None:
        raise LLMRecognitionError(f"模型未返回有效结果（stop_reason={response.stop_reason}）")
    return response.parsed_output, response.model


def _detect_deepseek(image_b64: str, prompt: str) -> Tuple[OutfitDetection, str]:
    import openai

    from ..config import get_settings

    s = get_settings()
    fmt = (
        "\n\n只输出一个 json 对象，不要其他文字，格式：\n"
        '{"items": [{"category": "类别键", "color": "颜色键", "description": "中文描述", '
        '"description_en": "English description", "box": [x0, y0, x1, y1]}]}\n'
        "category、color 必须使用上面词表中等号左边的英文键。"
    )
    try:
        response = llm._get_openai_client().chat.completions.create(
            model=s.deepseek_model,
            max_tokens=4096,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": prompt + fmt},
                {"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                    {"type": "text", "text": "请列出图中的单品，输出 json。"},
                ]},
            ],
        )
    except openai.AuthenticationError as e:
        raise LLMRecognitionError("DeepSeek API 密钥无效") from e
    except openai.APIStatusError as e:
        raise LLMRecognitionError(f"DeepSeek API 返回错误 {e.status_code}") from e
    except openai.APIConnectionError as e:
        raise LLMRecognitionError("无法连接 DeepSeek API") from e
    if not response.choices:
        raise LLMRecognitionError("DeepSeek 没有返回结果")
    return _parse_detection(response.choices[0].message.content), response.model or s.deepseek_model


# ---------------------------------------------------------------- 蒙版
def _clean(binary: np.ndarray, keep_parts: bool = False) -> np.ndarray:
    """去碎块、填孔、羽化。

    keep_parts=False：保留最大块及大小相近的块（如一双鞋）；
    keep_parts=True：衣服常被包带、手臂、头发分成几块，保留所有不太小的块。
    """
    if (binary > 127).sum() < 50:
        return np.zeros_like(binary)
    if not keep_parts:
        soft, _ = postprocess(binary)
        return soft
    b = (binary > 127).astype(np.uint8) * 255
    k = max(3, int(min(b.shape) * 0.006) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    b = cv2.morphologyEx(cv2.morphologyEx(b, cv2.MORPH_OPEN, kernel), cv2.MORPH_CLOSE, kernel, iterations=2)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(b, 8)
    if n <= 1:
        return np.zeros_like(b)
    largest = stats[1:, cv2.CC_STAT_AREA].max()
    keep = np.isin(lab, [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= 0.08 * largest])
    out = _fill_holes(keep.astype(np.uint8) * 255)
    return cv2.GaussianBlur(out, (0, 0), sigmaX=max(1.0, min(b.shape) / 600))


def _box_region(shape, box, grow: float) -> np.ndarray:
    h, w = shape
    x0, y0, x1, y1 = box
    gx, gy = int((x1 - x0) * grow), int((y1 - y0) * grow)
    m = np.zeros((h, w), np.uint8)
    m[max(0, y0 - gy):min(h, y1 + gy), max(0, x0 - gx):min(w, x1 + gx)] = 255
    return m


def _salient_in_box(bgr: np.ndarray, box, exclude: Optional[np.ndarray] = None) -> np.ndarray:
    """在框（略放大）内做显著性分割；exclude 为不应包含的像素（如身上的衣服）。"""
    h, w = bgr.shape[:2]
    x0, y0, x1, y1 = box
    px, py = int((x1 - x0) * 0.15) + 6, int((y1 - y0) * 0.15) + 6
    cx0, cy0, cx1, cy1 = max(0, x0 - px), max(0, y0 - py), min(w, x1 + px), min(h, y1 + py)
    crop = bgr[cy0:cy1, cx0:cx1]
    try:
        raw = _rembg_segment(crop) if rembg_available() else None
    except Exception:  # noqa: BLE001
        raw = None
    if raw is None or (raw > 127).mean() < 0.02:
        raw = grabcut_segment(crop, (x0 - cx0, y0 - cy0, x1 - cx0, y1 - cy0))
    full = np.zeros((h, w), np.uint8)
    full[cy0:cy1, cx0:cx1] = raw
    full &= _box_region((h, w), box, 0.04)
    if exclude is not None:
        full[exclude] = 0
    return full


def _mask_for(bgr: np.ndarray, det: Dict, labels: Optional[np.ndarray], mode: Mode) -> np.ndarray:
    shape = bgr.shape[:2]
    box = det["box"]
    area = max(1, (box[2] - box[0]) * (box[3] - box[1]))
    cats = CLOTH_CLASSES.get(det["category"])
    if mode == "outfit" and labels is not None and cats:
        m = (np.isin(labels, cats).astype(np.uint8) * 255) & _box_region(shape, box, 0.04)
        if (m > 0).sum() >= 0.12 * area:
            return _clean(m, keep_parts=True)
    exclude = None
    if mode == "outfit" and labels is not None and not cats:
        exclude = labels > 0  # 鞋、包、配饰：去掉身上衣服的像素
    return _clean(_salient_in_box(bgr, box, exclude))


def _bbox(mask: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
    ys, xs = np.where(mask > 127)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def _iou(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


def _local_outfit(bgr: np.ndarray, labels: Optional[np.ndarray]) -> List[Piece]:
    """无 AI：按服装解析的三类像素各拆一件。"""
    if labels is None:
        return []
    total = max(1, int((labels > 0).sum()))
    pieces = []
    for cls, cat, conf in ((UPPER, "top", 0.45), (LOWER, None, 0.0), (FULL, "dress", 0.6)):
        m = (labels == cls).astype(np.uint8) * 255
        if (m > 0).sum() < 0.08 * total:
            continue
        m = _clean(m, keep_parts=True)
        b = _bbox(m)
        if b:
            pieces.append(Piece(cat, conf, m, b))
    return pieces


def _local_flat(bgr: np.ndarray) -> List[Piece]:
    """无 AI：整图显著性分割后按连通块拆分。"""
    try:
        raw = _rembg_segment(bgr) if rembg_available() else None
    except Exception:  # noqa: BLE001
        raw = None
    # 显著性分割往往只抓最显眼的一两件；再用"与背景色不同"的粗分割补上其余单品
    from .segmentation import best_coarse_mask

    small, scale = _resize_long(bgr, 900)
    coarse = cv2.resize(best_coarse_mask(small), (bgr.shape[1], bgr.shape[0]), interpolation=cv2.INTER_NEAREST)
    raw = coarse if raw is None else np.maximum(raw, coarse)
    binary = (raw > 127).astype(np.uint8) * 255
    k = max(3, int(min(binary.shape) * 0.01) | 1)
    binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    if n <= 1:
        return []
    largest = stats[1:, cv2.CC_STAT_AREA].max()
    pieces = []
    for i in np.argsort(stats[1:, cv2.CC_STAT_AREA])[::-1][:MAX_PIECES] + 1:
        if stats[i, cv2.CC_STAT_AREA] < max(0.08 * largest, 0.004 * binary.size):
            continue
        m = _fill_holes((lab == i).astype(np.uint8) * 255)
        m = cv2.GaussianBlur(m, (0, 0), sigmaX=max(1.0, min(m.shape) / 600))
        b = _bbox(m)
        if b:
            pieces.append(Piece(None, 0.0, m, b))
    return pieces


def parse(bgr: np.ndarray, mode: Mode = "outfit") -> ParseResult:
    notes: List[str] = []
    detections: Optional[List[Dict]] = None
    detector = "local"
    if llm.is_configured():
        try:
            detections, detector = detect(bgr, mode)
        except Exception as e:  # noqa: BLE001
            log.warning("AI 拆分失败，改用本地算法：%s", e)
            notes.append(f"AI 识别暂不可用（{e}），已改用本地算法")

    labels = None
    if mode == "outfit":
        focus = None
        if detections:
            xs0, ys0, xs1, ys1 = zip(*(d["box"] for d in detections))
            focus = (min(xs0), min(ys0), max(xs1), max(ys1))
        else:
            focus = person_box(bgr)
        try:
            labels = _labels_for(bgr, focus)
        except Exception as e:  # noqa: BLE001
            log.warning("服装解析失败：%s", e)
        if labels is None:
            notes.append("服装解析模型不可用，衣服的边缘可能不够准确")

    pieces: List[Piece] = []
    if detections:
        for d in detections:
            m = _mask_for(bgr, d, labels, mode)
            b = _bbox(m)
            if b is None or (m > 127).mean() < 0.002:
                continue
            if any(p.category == d["category"] and _iou(p.box, b) > 0.7 for p in pieces):
                continue  # 同一件被列了两次
            pieces.append(Piece(d["category"], 0.85, m, b, d["color"], d["description"],
                                d["description_en"], detector))
    else:
        pieces = _local_outfit(bgr, labels) if mode == "outfit" else _local_flat(bgr)
        if mode == "outfit" and not llm.is_configured():
            notes.append("未配置 AI 识别，只能拆出上装、下装和连衣裙；鞋、包和配饰需要 AI 识别")
    if not pieces:
        notes.append("没有在照片里找到可拆分的单品")
    # 自上而下、自左而右排序，和照片里的位置一致
    pieces.sort(key=lambda p: (p.box[1] // max(1, bgr.shape[0] // 8), p.box[0]))
    return ParseResult(pieces, detector, notes)


__all__ = ["parse", "Piece", "ParseResult", "cloth_labels", "CATEGORIES"]
