"""算法模块单元测试：质量分流、分割、保真校验、识别、推荐。"""
import cv2
import numpy as np

from app.pipeline import enhancement, quality, recognition, segmentation
from app.pipeline.imaging import ImageValidationError, pil_to_bgr, validate_and_normalize
from app.services import recommend as rec
from tests.conftest import degrade, garment_image, to_bytes


def _route(img):
    bgr = pil_to_bgr(img)
    rep = quality.assess_image(bgr)
    seg = segmentation.segment(bgr)
    quality.assess_completeness(rep, seg.mask)
    return quality.route(rep), seg


def test_clear_image_passes_and_segments_well():
    img = garment_image()
    rep, seg = _route(img)
    assert rep.route == "pass", rep.to_dict()
    # 与真实多边形蒙版比较 IoU
    gt = np.zeros((800, 800), np.uint8)
    from tests.conftest import TSHIRT
    cv2.fillPoly(gt, [np.array(TSHIRT, np.int32)], 255)
    pred = seg.mask > 127
    iou = (pred & (gt > 0)).sum() / (pred | (gt > 0)).sum()
    assert iou > 0.9, iou


def test_blurry_dark_image_routed_to_enhance():
    rep, _ = _route(degrade(garment_image()))
    assert rep.route == "enhance", rep.to_dict()
    assert any("清晰度" in r or "光照" in r for r in rep.reasons)


def test_cropped_garment_routed_to_recapture():
    rep, _ = _route(garment_image(shift=(-300, -200)))  # 衣物大半超出画面
    assert rep.route == "recapture", rep.to_dict()
    assert "不完整" in rep.reasons[0]


def test_overexposed_image_routed_to_recapture():
    img = garment_image(color=(250, 250, 250), bg=(255, 255, 255), stripes=False)
    rep, _ = _route(img)
    assert rep.route == "recapture"


def test_enhancement_improves_and_passes_fidelity():
    img = degrade(garment_image())
    bgr = pil_to_bgr(img)
    seg = segmentation.segment(bgr)
    before = quality.assess_image(bgr)
    res = enhancement.enhance(bgr, seg.mask, "full")
    assert res.mode in ("full", "basic_fallback")
    assert res.fidelity["basic"]["passed"]
    out = cv2.cvtColor(res.bgr, cv2.COLOR_BGR2GRAY)
    m = res.alpha > 127
    assert out[m].mean() > cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)[seg.mask > 127].mean() + 15  # 更亮
    assert res.bgr.shape[:2] == (enhancement.OUTPUT_SIZE, enhancement.OUTPUT_SIZE)  # 统一画布
    assert before.sharpness_score < 0.6


def test_fidelity_rejects_color_change_and_pattern_tampering():
    img = pil_to_bgr(garment_image())
    seg = segmentation.segment(img)
    ref, alpha = enhancement.to_square_canvas(img, seg.mask)
    hsv = cv2.cvtColor(ref, cv2.COLOR_BGR2HSV)
    hsv[:, :, 0] = (hsv[:, :, 0].astype(int) + 60) % 180  # 改色
    recolored = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    assert not enhancement.fidelity_check(ref, recolored, alpha)["passed"]
    smoothed = cv2.GaussianBlur(ref, (0, 0), 12)  # 抹掉条纹
    assert not enhancement.fidelity_check(ref, smoothed, alpha)["passed"]
    assert enhancement.fidelity_check(ref, ref.copy(), alpha)["passed"]


def test_color_recognition():
    for rgb, expected in [((200, 40, 50), "red"), ((30, 60, 170), "blue"), ((30, 30, 30), "black")]:
        bgr = pil_to_bgr(garment_image(color=rgb, stripes=False))
        seg = segmentation.segment(bgr)
        r = recognition.recognize(bgr, seg.mask)
        assert r.color == expected, (rgb, r.color, r.details)
        assert r.confidence["color"] >= 0.6


def test_heuristic_category_is_marked_pending():
    bgr = pil_to_bgr(garment_image())
    r = recognition.recognize(bgr, segmentation.segment(bgr).mask)
    assert "category" in r.pending  # 无训练模型时，类别必须待确认
    r2 = recognition.recognize(bgr, segmentation.segment(bgr).mask, known={"category": "top"})
    assert r2.category == "top" and "category" not in r2.pending


def test_upload_validation():
    import pytest
    with pytest.raises(ImageValidationError):
        validate_and_normalize(b"not an image")
    with pytest.raises(ImageValidationError):
        validate_and_normalize(to_bytes(garment_image(size=100).resize((60, 60))))
    big = garment_image(size=800).resize((3000, 3000))
    n = validate_and_normalize(to_bytes(big))
    assert max(n.image.size) == 2048


class _C:
    def __init__(self, id, category, color, season, name=None):
        self.id, self.category, self.color, self.season = id, category, color, season
        self.name = name or f"#{id}"
        self.processing_status = "done"


def test_recommend_respects_season_color_and_usage():
    items = [
        _C(1, "top", "white", "summer"), _C(2, "top", "red", "winter"),
        _C(3, "pants", "navy", "all"), _C(4, "pants", "green", "summer"),
        _C(5, "shoes", "white", "all"), _C(6, "outerwear", "black", "winter"),
        _C(7, "top", "gray", "summer"),
    ]
    out = rec.recommend(items, {1: 10, 7: 0}, season="summer", count=3, seed=1)
    assert out
    for r in out:
        ids = {c.id for c in r["items"]}
        assert 2 not in ids and 6 not in ids  # 冬季单品、夏季不推外套
        assert r["reasons"]
    # 少穿的 7 号优先于常穿的 1 号
    assert 7 in {c.id for c in out[0]["items"]}
    winter = rec.recommend(items, {}, season="winter", count=1, seed=1)
    assert any(c.category == "outerwear" for c in winter[0]["items"])


def test_color_harmony_rules():
    assert rec.color_harmony(["black", "white", "gray"])[0] == 1.0
    assert rec.color_harmony(["red", "green", "yellow"])[0] < 0.5
