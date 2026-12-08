"""图像质量判定与分流（FR-04，5.2 节）。

三项指标：
* 清晰度 —— 拉普拉斯方差（统一缩放到 512 长边后计算，消除分辨率影响）；
* 亮度/对比度 —— 灰度直方图的均值、标准差与过曝/欠曝像素占比；
* 主体完整度 —— 分割蒙版的面积占比与贴边程度。

加权得到综合分并分流为 pass（直接入库）/ enhance（建议增强）/ recapture（建议重拍）。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

import cv2
import numpy as np

from ..config import get_settings
from .imaging import resize_long

WEIGHTS = {"sharpness": 0.40, "brightness": 0.25, "completeness": 0.35}


@dataclass
class QualityReport:
    sharpness: float = 0.0
    sharpness_score: float = 0.0
    brightness: float = 0.0
    contrast: float = 0.0
    overexposed_ratio: float = 0.0
    underexposed_ratio: float = 0.0
    brightness_score: float = 0.0
    mask_area_ratio: Optional[float] = None
    border_touch: Optional[float] = None
    completeness_score: Optional[float] = None
    total_score: float = 0.0
    route: str = "pending"  # pass / enhance / recapture
    reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        d = asdict(self)
        return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in d.items()}


def _clip01(x: float) -> float:
    return float(max(0.0, min(1.0, x)))


def assess_image(bgr: np.ndarray) -> QualityReport:
    """清晰度与亮度（不依赖分割结果）。"""
    s = get_settings()
    small, _ = resize_long(bgr, 512)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    r = QualityReport()
    # 先轻度高斯平滑再求拉普拉斯方差：抑制噪声对"清晰度"的虚高贡献
    r.sharpness = float(cv2.Laplacian(cv2.GaussianBlur(gray, (0, 0), 1.0), cv2.CV_64F).var())
    r.sharpness_score = _clip01((r.sharpness - s.sharpness_min) / (s.sharpness_good - s.sharpness_min))

    r.brightness = float(gray.mean())
    r.contrast = float(gray.std())
    r.overexposed_ratio = float((gray >= 250).mean())
    r.underexposed_ratio = float((gray <= 8).mean())
    if r.brightness < s.brightness_low:
        b = r.brightness / s.brightness_low
    elif r.brightness > s.brightness_high:
        b = (255 - r.brightness) / (255 - s.brightness_high)
    else:
        b = 1.0
    contrast_term = _clip01(r.contrast / 40.0)
    exposure_pen = _clip01(r.overexposed_ratio / s.overexposed_ratio_max)
    r.brightness_score = _clip01(b * (0.6 + 0.4 * contrast_term) * (1 - 0.5 * exposure_pen))
    return r


def border_touch_ratio(mask: np.ndarray) -> float:
    """四条边中被蒙版覆盖比例的最大值；衣物被画面截断时该值明显升高。"""
    m = mask > 127
    sides = [m[0, :], m[-1, :], m[:, 0], m[:, -1]]
    return float(max(side.mean() for side in sides))


def assess_completeness(report: QualityReport, mask: np.ndarray) -> QualityReport:
    s = get_settings()
    area = float((mask > 127).mean())
    touch = border_touch_ratio(mask)
    report.mask_area_ratio = area
    report.border_touch = touch
    area_term = _clip01(area / s.completeness_min_area)
    if area > 0.92:  # 几乎占满画面：多为特写/局部或分割失败
        area_term = 0.3
    border_term = _clip01(1 - touch / s.completeness_max_border_touch)
    report.completeness_score = _clip01(area_term * border_term)
    return report


def route(report: QualityReport) -> QualityReport:
    """综合分与分流结论。"""
    s = get_settings()
    comp = report.completeness_score if report.completeness_score is not None else 0.5
    report.total_score = _clip01(
        WEIGHTS["sharpness"] * report.sharpness_score
        + WEIGHTS["brightness"] * report.brightness_score
        + WEIGHTS["completeness"] * comp
    )
    reasons: List[str] = []
    severe_overexposure = report.overexposed_ratio > s.overexposed_ratio_max
    if comp < 0.4:
        reasons.append("衣物主体不完整（被遮挡、超出画面或只拍到局部）")
    if severe_overexposure:
        reasons.append("画面严重过曝，细节已丢失")
    if reasons or report.total_score < s.quality_recapture_score:
        if not reasons:
            reasons.append("综合质量过低，无法可靠复原")
        report.route = "recapture"
    elif (
        report.total_score >= s.quality_pass_score
        and report.sharpness_score >= 0.6
        and report.brightness_score >= 0.6
    ):
        report.route = "pass"
    else:
        if report.sharpness_score < 0.6:
            reasons.append("清晰度偏低")
        if report.brightness_score < 0.6:
            reasons.append("光照或对比度异常")
        if not reasons:
            reasons.append("综合质量一般，建议增强")
        report.route = "enhance"
    report.reasons = reasons
    return report
