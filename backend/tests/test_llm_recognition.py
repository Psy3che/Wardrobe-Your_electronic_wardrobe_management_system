"""AI 属性识别（Claude）：用替身客户端测试请求格式、结果映射与失败回退，不访问外部网络。"""
from types import SimpleNamespace

import pytest

from app.config import get_settings
from app.pipeline import llm_recognition, recognition, segmentation
from app.pipeline.imaging import pil_to_bgr
from tests.conftest import garment_image


class FakeMessages:
    def __init__(self, labels=None, stop_reason="end_turn", exc=None):
        self.labels, self.stop_reason, self.exc = labels, stop_reason, exc
        self.calls = []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return SimpleNamespace(
            parsed_output=self.labels,
            stop_reason=self.stop_reason,
            model=kwargs["model"],
            usage=SimpleNamespace(input_tokens=900, output_tokens=80),
        )


@pytest.fixture
def fake(monkeypatch):
    def install(**kw):
        msgs = FakeMessages(**kw)
        monkeypatch.setattr(llm_recognition, "_get_client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=msgs)))
        monkeypatch.setattr(get_settings(), "recognizer", "claude")
        return msgs
    return install


def _labels(**over):
    base = dict(is_clothing=True, category="outerwear", category_confidence=0.93, color="red",
                color_confidence=0.9, season="autumn", season_confidence=0.75, description="红色短款夹克")
    base.update(over)
    return llm_recognition.GarmentLabels(**base)


def _sample():
    bgr = pil_to_bgr(garment_image(stripes=False))
    return bgr, segmentation.segment(bgr).mask


def test_claude_labels_are_used_and_request_is_well_formed(fake):
    msgs = fake(labels=_labels())
    bgr, mask = _sample()
    r = recognition.recognize(bgr, mask)
    assert (r.category, r.color, r.season) == ("outerwear", "red", "autumn")
    assert r.pending == []
    assert r.name_hint == "红色短款夹克"
    assert r.versions["category"].startswith("claude:")

    call = msgs.calls[0]
    assert call["model"] == get_settings().claude_model
    assert call["output_format"] is llm_recognition.GarmentLabels
    image = call["messages"][0]["content"][0]
    assert image["type"] == "image" and image["source"]["media_type"] == "image/jpeg"


def test_low_confidence_fields_are_pending(fake):
    fake(labels=_labels(category_confidence=0.4, season_confidence=0.3))
    r = recognition.recognize(*_sample())
    assert set(r.pending) == {"category", "season"}


def test_user_confirmed_fields_override_claude(fake):
    fake(labels=_labels())
    r = recognition.recognize(*_sample(), known={"category": "top", "season": "summer"})
    assert (r.category, r.season) == ("top", "summer")
    assert r.versions["category"] == "user"


@pytest.mark.parametrize("kw", [
    {"exc": RuntimeError("network down")},
    {"labels": None, "stop_reason": "refusal"},
    {"labels": _labels(is_clothing=False)},
])
def test_failure_falls_back_to_local(fake, kw):
    fake(**kw)
    r = recognition.recognize(*_sample())
    assert r.versions["category"] == recognition.HEURISTIC_VERSION
    assert "llm_error" in r.details
    assert r.color == "red"  # 本地颜色识别仍然有效


def test_local_mode_never_calls_api(fake, monkeypatch):
    msgs = fake(labels=_labels())
    monkeypatch.setattr(get_settings(), "recognizer", "local")
    recognition.recognize(*_sample())
    assert msgs.calls == []
