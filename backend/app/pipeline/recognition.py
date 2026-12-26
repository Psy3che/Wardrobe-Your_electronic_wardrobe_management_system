"""属性识别与自动标注（FR-06，5.5 节）。

* 主色调 —— 蒙版内像素在 Lab 空间做 k-means，按预设色卡归类；置信度综合
  主色占比与色卡距离。该部分不依赖训练，任何环境都可运行。
* AI 识别 —— 配置了 Anthropic API 密钥时，类别 / 颜色 / 季节优先由 Claude 视觉模型
  判断（``llm_recognition.py``），只发送去背景抠图；失败时自动退回下面的本地算法。
* 类别 —— 本地优先使用 ResNet50 主干 + 分类头（``scripts/train_classifier.py`` 微调，
  通过 ``WARDROBE_RECOGNIZER_WEIGHTS`` 配置）；未配置时使用基于蒙版形状的
  启发式规则，其置信度上限较低，通常会被标记为"待确认"交由人工校正。
* 季节 —— 由类别、颜色明度与纹理能量（厚薄/针织感的近似）推断。

置信度低于阈值的字段进入 ``pending_fields``，不阻断入库。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from ..config import get_settings
from ..vocab import CATEGORIES, PALETTE
from . import llm_recognition

log = logging.getLogger(__name__)

HEURISTIC_VERSION = "heuristic-shape-v1"
COLOR_VERSION = "lab-kmeans-palette-v1"
SEASON_VERSION = "rule-season-v1"


@dataclass
class Recognition:
    category: str
    color: str
    color_hex: str
    season: str
    confidence: Dict[str, float]
    pending: List[str]
    versions: Dict[str, str]
    details: Dict = field(default_factory=dict)
    name_hint: str = ""
    name_hint_en: str = ""


def _bgr_to_lab(bgr: np.ndarray) -> np.ndarray:
    """uint8 BGR -> 标准 CIELAB（L 0..100，a/b 有符号），用于感知均匀的色差计算。"""
    f = bgr.reshape(-1, 1, 3).astype(np.float32) / 255.0
    return cv2.cvtColor(f, cv2.COLOR_BGR2LAB).reshape(-1, 3)


def _lab_to_bgr(lab: np.ndarray) -> np.ndarray:
    f = cv2.cvtColor(lab.reshape(1, 1, 3).astype(np.float32), cv2.COLOR_LAB2BGR)
    return np.clip(f[0, 0] * 255, 0, 255).astype(np.uint8)


def _rgb_to_lab(rgb: Tuple[int, int, int]) -> np.ndarray:
    return _bgr_to_lab(np.uint8([list(rgb)[::-1]]))[0]


_PALETTE_LAB = {k: _rgb_to_lab(v) for k, v in PALETTE.items()}


# ---------------------------------------------------------------- 颜色
def recognize_color(bgr: np.ndarray, mask: np.ndarray) -> Tuple[str, str, float, Dict]:
    m = cv2.erode((mask > 127).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    pixels = bgr[m]
    if len(pixels) < 50:
        return "gray", "#8c8c8c", 0.0, {}
    if len(pixels) > 20000:
        idx = np.random.default_rng(0).choice(len(pixels), 20000, replace=False)
        pixels = pixels[idx]
    lab = _bgr_to_lab(pixels)
    k = 4
    _, labels, centers = cv2.kmeans(
        lab, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5), 3, cv2.KMEANS_PP_CENTERS
    )
    counts = np.bincount(labels.ravel(), minlength=k) / len(labels)
    # 每个簇映射到最近色卡，再按色卡合并占比
    votes: Dict[str, float] = {}
    dists: Dict[str, List[Tuple[float, float]]] = {}
    for c, share in zip(centers, counts):
        name, d = min(((n, float(np.linalg.norm(c - pl))) for n, pl in _PALETTE_LAB.items()), key=lambda t: t[1])
        votes[name] = votes.get(name, 0.0) + float(share)
        dists.setdefault(name, []).append((d, float(share)))
    best = max(votes, key=votes.get)
    share = votes[best]
    dist = sum(d * w for d, w in dists[best]) / max(1e-6, sum(w for _, w in dists[best]))
    conf = 0.6 * min(1.0, share / 0.6) + 0.4 * (1 - min(dist, 40.0) / 40.0)
    # 主色簇的实际颜色（而非色卡色）作为展示用 hex
    best_center = max(
        ((c, s) for c, s in zip(centers, counts)
         if min(_PALETTE_LAB, key=lambda n: np.linalg.norm(c - _PALETTE_LAB[n])) == best),
        key=lambda t: t[1],
    )[0]
    bgr_px = _lab_to_bgr(best_center)
    hex_ = "#{:02x}{:02x}{:02x}".format(int(bgr_px[2]), int(bgr_px[1]), int(bgr_px[0]))
    return best, hex_, float(round(conf, 3)), {"votes": {k: round(v, 3) for k, v in votes.items()}, "palette_distance": round(dist, 2)}


# ---------------------------------------------------------------- 类别：启发式
def shape_features(mask: np.ndarray) -> Dict[str, float]:
    m = (mask > 127).astype(np.uint8)
    ys, xs = np.where(m > 0)
    if len(xs) == 0:
        return {}
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    crop = m[y0:y1, x0:x1]
    h, w = crop.shape
    fill = float(crop.mean())

    def row_width(frac: float) -> float:
        r = crop[min(h - 1, int(h * frac))]
        nz = np.where(r > 0)[0]
        return float((nz.max() - nz.min() + 1) / w) if len(nz) else 0.0

    # 下部中线是否为空（两条裤腿 / 一双鞋之间的间隙）
    lower = crop[int(h * 0.75):, int(w * 0.45):int(w * 0.55)]
    center_gap = float(1 - lower.mean()) if lower.size else 0.0
    # 轮廓凸性：包袋/鞋较凸，上衣（袖子）较凹
    contours, _ = cv2.findContours(crop, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cnt = max(contours, key=cv2.contourArea)
    hull = cv2.convexHull(cnt)
    solidity = float(cv2.contourArea(cnt) / max(1.0, cv2.contourArea(hull)))
    return {
        "aspect": float(h / w),
        "fill": fill,
        "w_top": row_width(0.12),
        "w_mid": row_width(0.5),
        "w_bottom": row_width(0.88),
        "center_gap": center_gap,
        "solidity": solidity,
        "area_ratio": float(m.mean()),
    }


def heuristic_category(mask: np.ndarray) -> Tuple[str, float, Dict]:
    f = shape_features(mask)
    if not f:
        return "top", 0.0, {}
    a, fill, sol = f["aspect"], f["fill"], f["solidity"]
    flare = f["w_bottom"] - f["w_top"]
    score = {k: 0.0 for k in CATEGORIES}
    # 裤装：竖长、下部中间有间隙
    tall = a > 1.3
    score["pants"] += (2.2 * f["center_gap"] if tall else 0) + (0.8 if tall else 0) + (0.4 if 0.4 < fill < 0.75 else 0)
    # 鞋履：扁宽、较凸
    score["shoes"] += (1.4 if a < 0.75 else 0) + (0.6 if sol > 0.8 else 0) + (0.3 if f["area_ratio"] < 0.2 else 0)
    # 包袋：近似方形、凸、填充高
    score["bag"] += (0.9 if 0.75 <= a <= 1.4 else 0) + (0.9 if sol > 0.85 else 0) + (0.6 if fill > 0.7 else 0)
    # 连衣裙：很长、下摆外扩
    score["dress"] += (1.1 if a > 1.6 else 0) + (0.8 if flare > 0.1 else 0) + (0.3 if f["center_gap"] < 0.2 else 0)
    # 裙装：中等长度、梯形
    score["skirt"] += (0.8 if 0.8 <= a <= 1.5 else 0) + (1.0 if flare > 0.25 else 0) + (0.4 if sol > 0.85 else 0)
    # 上衣：袖子导致凹、宽度变化不大
    score["top"] += (0.9 if 0.7 <= a <= 1.3 else 0) + (0.9 if sol < 0.82 else 0) + (0.3 if abs(flare) < 0.2 else 0)
    # 外套：较长的上衣形态
    score["outerwear"] += (0.8 if 1.2 <= a <= 1.9 else 0) + (0.8 if sol < 0.85 else 0) + (0.2 if f["center_gap"] < 0.2 else 0)
    # 配饰：细长或面积很小、填充低
    score["accessory"] += (1.6 if fill < 0.3 else 0) + (1.0 if sol < 0.6 else 0) + (0.6 if f["area_ratio"] < 0.08 else 0)
    keys = list(score)
    vals = np.array([score[k] for k in keys]) * 2.0
    probs = np.exp(vals - vals.max())
    probs /= probs.sum()
    i = int(np.argmax(probs))
    # 启发式规则可信度有限：置信度上限设为 0.55（低于默认阈值 0.6），
    # 即未配置训练好的识别模型时，类别一律标记为"待确认"，由用户校正兜底。
    conf = float(min(0.55, probs[i]))
    return keys[i], round(conf, 3), {"features": {k: round(v, 3) for k, v in f.items()},
                                     "scores": {k: round(float(p), 3) for k, p in zip(keys, probs)}}


# ---------------------------------------------------------------- 类别：ResNet50（可选）
_resnet = None
_resnet_classes: List[str] = []


def resnet_available() -> bool:
    s = get_settings()
    if not s.recognizer_weights:
        return False
    try:
        import torch  # noqa: F401
        import torchvision  # noqa: F401
    except ImportError:
        return False
    return True


def resnet_category(bgr: np.ndarray, mask: np.ndarray) -> Tuple[str, float, Dict]:
    global _resnet, _resnet_classes
    import torch
    import torchvision

    s = get_settings()
    if _resnet is None:
        ckpt = torch.load(s.recognizer_weights, map_location="cpu")
        _resnet_classes = ckpt["classes"]
        model = torchvision.models.resnet50()
        model.fc = torch.nn.Linear(model.fc.in_features, len(_resnet_classes))
        model.load_state_dict(ckpt["state_dict"])
        model.eval()
        _resnet = model
    alpha = (mask.astype(np.float32) / 255.0)[..., None]
    img = (bgr * alpha + 255 * (1 - alpha)).astype(np.uint8)
    rgb = cv2.cvtColor(cv2.resize(img, (224, 224), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
    x = torch.from_numpy(rgb).permute(2, 0, 1).float() / 255.0
    x = (x - torch.tensor([0.485, 0.456, 0.406])[:, None, None]) / torch.tensor([0.229, 0.224, 0.225])[:, None, None]
    with torch.no_grad():
        probs = torch.softmax(_resnet(x[None]), dim=1)[0].numpy()
    i = int(np.argmax(probs))
    return _resnet_classes[i], round(float(probs[i]), 3), {"scores": {c: round(float(p), 3) for c, p in zip(_resnet_classes, probs)}}


# ---------------------------------------------------------------- 季节
def recognize_season(category: str, color_key: str, bgr: np.ndarray, mask: np.ndarray) -> Tuple[str, float, Dict]:
    m = cv2.erode((mask > 127).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    # 纹理能量：针织、粗花呢等厚面料纹理更强
    hp = gray - cv2.GaussianBlur(gray, (0, 0), 3)
    texture = float(np.abs(hp[m]).mean()) if m.any() else 0.0
    lightness = float(gray[m].mean()) if m.any() else 128.0
    dark = color_key in {"black", "navy", "brown", "burgundy", "olive"}
    light = color_key in {"white", "beige", "lightblue", "pink", "yellow"}

    if category in {"bag", "accessory", "shoes"}:
        season, conf = "all", 0.65
    elif category == "outerwear":
        season, conf = ("winter", 0.6) if (dark or texture > 6) else ("autumn", 0.5)
    elif category in {"dress", "skirt"}:
        season, conf = ("summer", 0.6) if (light or lightness > 150) else ("spring", 0.45)
    elif category == "top":
        if texture > 7:
            season, conf = "autumn", 0.5
        elif light:
            season, conf = "summer", 0.5
        else:
            season, conf = "spring", 0.4
    else:  # pants
        season, conf = ("all", 0.5) if not light else ("summer", 0.45)
    return season, conf, {"texture_energy": round(texture, 2), "lightness": round(lightness, 1)}


# ---------------------------------------------------------------- 入口
def _palette_hex(key: str) -> str:
    r, g, b = PALETTE[key]
    return f"#{r:02x}{g:02x}{b:02x}"


def recognize(bgr: np.ndarray, mask: np.ndarray, known: Optional[Dict[str, str]] = None,
              hint: Optional[Dict] = None) -> Recognition:
    """known: 用户已确认的字段（如上传时指定的类别），直接采用且置信度为 1。

    hint: 穿搭照拆分时得到的先验（类别、描述及类别置信度）。AI 识别可用时以 AI 对单品抠图的判断为准，
    不可用时用它代替本地形状启发式。
    """
    s = get_settings()
    known = known or {}
    hint = hint or {}
    details: Dict = {}
    versions: Dict[str, str] = {"color": COLOR_VERSION, "season": SEASON_VERSION}

    # 本地颜色始终计算：主色簇的实测色值用于展示色块，也作为 AI 失败时的兜底
    color, hex_, c_conf, details["color"] = recognize_color(bgr, mask)

    llm: Optional[Dict] = None
    if llm_recognition.is_configured() and not all(f in known for f in ("category", "color", "season")):
        try:
            llm = llm_recognition.recognize(bgr, mask)
        except Exception as e:  # noqa: BLE001 —— 任何失败都退回本地算法
            log.warning("AI 识别失败，退回本地算法：%s", e)
            details["llm_error"] = str(e)

    if llm is not None:
        tag = f"{llm.get('backend', 'claude')}:{llm['model']}"
        details["llm"] = {k: llm.get(k) for k in ("description", "description_en", "model", "usage")}
        details["llm"]["local_color"] = color
        if llm["color"] != color:
            hex_ = _palette_hex(llm["color"])
        color, c_conf = llm["color"], llm["confidence"]["color"]
        category, cat_conf = llm["category"], llm["confidence"]["category"]
        season, s_conf = llm["season"], llm["confidence"]["season"]
        versions = {"category": tag, "color": tag, "season": tag}
    else:
        category, cat_conf = None, 0.0
        if "category" in known:
            category, cat_conf = known["category"], 1.0
            versions["category"] = "user"
        elif hint.get("category") in CATEGORIES:
            category, cat_conf = hint["category"], float(hint.get("category_confidence", 0.5))
            versions["category"] = hint.get("source", "outfit-parse")
        else:
            if resnet_available():
                try:
                    category, cat_conf, details["category"] = resnet_category(bgr, mask)
                    versions["category"] = "resnet50-finetuned"
                except Exception as e:  # noqa: BLE001
                    log.warning("ResNet50 识别失败，退回启发式：%s", e)
            if category is None:
                category, cat_conf, details["category"] = heuristic_category(mask)
                versions["category"] = HEURISTIC_VERSION
        season, s_conf = None, 0.0

    # 用户已确认的字段始终优先
    if "category" in known:
        category, cat_conf = known["category"], 1.0
        versions["category"] = "user"
    if "color" in known:
        if known["color"] != color:
            hex_ = _palette_hex(known["color"]) if known["color"] in PALETTE else hex_
        color, c_conf = known["color"], 1.0
        versions["color"] = "user"
    if "season" in known:
        season, s_conf = known["season"], 1.0
        versions["season"] = "user"
    elif season is None:
        season, s_conf, details["season"] = recognize_season(category, color, bgr, mask)

    conf = {"category": float(cat_conf), "color": float(c_conf), "season": float(s_conf)}
    pending = [k for k, v in conf.items() if v < s.confidence_threshold]
    name_hint = llm["description"] if llm else (hint.get("description") or "")
    name_hint_en = (llm.get("description_en") or "") if llm else (hint.get("description_en") or "")
    return Recognition(category, color, hex_, season, conf, pending, versions, details, name_hint, name_hint_en)
