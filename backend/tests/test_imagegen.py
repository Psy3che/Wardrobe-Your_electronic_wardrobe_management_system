"""AI 商品图生成：请求格式（用替身 HTTP 服务）与拆分流程中的后台生成。"""
import base64
import io
import json
import time

import httpx
import pytest
from PIL import Image

from app.config import get_settings
from app.pipeline import imagegen, outfit
from tests.conftest import to_bytes, wait_jobs
from tests.test_parse import flatlay


def _png(color=(250, 250, 250)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (640, 640), color).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def fake_http(monkeypatch):
    """拦截 httpx.Client，记录请求并返回预设响应。"""
    calls = []
    responses = {}

    def handler(request: httpx.Request):
        calls.append(request)
        for prefix, resp in responses.items():
            if str(request.url).startswith(prefix):
                return resp(request) if callable(resp) else resp
        return httpx.Response(404)

    real = httpx.Client

    def client(*a, **kw):
        kw.pop("transport", None)
        return real(*a, transport=httpx.MockTransport(handler), **kw)

    monkeypatch.setattr(imagegen.httpx, "Client", client)
    return calls, responses


@pytest.fixture
def settings(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "imagegen", "auto")
    monkeypatch.setattr(s, "ark_api_key", "")
    monkeypatch.setattr(s, "dashscope_api_key", "")
    monkeypatch.setattr(s, "modelscope_api_key", "")
    return s


def test_backend_selection(settings, monkeypatch):
    assert imagegen.backend() is None
    monkeypatch.setattr(settings, "dashscope_api_key", "sk-x")
    assert imagegen.backend() == "dashscope"
    monkeypatch.setattr(settings, "ark_api_key", "ark-x")
    assert imagegen.backends() == ["ark", "dashscope"]
    monkeypatch.setattr(settings, "modelscope_api_key", "ms-x")
    assert imagegen.backends() == ["modelscope", "ark", "dashscope"]  # 免费的在前
    assert imagegen.status().startswith("modelscope:") and " → ark:" in imagegen.status()
    monkeypatch.setattr(settings, "imagegen", "ark")
    assert imagegen.backends() == ["ark"]
    monkeypatch.setattr(settings, "imagegen", "off")
    assert imagegen.backend() is None


def test_free_first_then_paid_fallback(settings, monkeypatch, fake_http):
    calls, responses = fake_http
    monkeypatch.setattr(settings, "modelscope_api_key", "ms-key")
    monkeypatch.setattr(settings, "ark_api_key", "ark-key")
    # 魔搭失败 → 改用火山方舟
    responses[settings.modelscope_base_url] = httpx.Response(429, json={})
    responses[settings.ark_base_url] = httpx.Response(
        200, json={"data": [{"b64_json": base64.b64encode(_png()).decode()}]})
    _, tag = imagegen.generate(Image.new("RGB", (500, 500)), "T 恤", "top")
    assert tag.startswith("ai:ark:")
    # 魔搭成功 → 不调用火山方舟（不花钱）
    n_ark = sum(1 for c in calls if c.url.host in settings.ark_base_url)
    responses[settings.modelscope_base_url] = lambda req: (
        httpx.Response(200, json={"task_id": "t"}) if req.method == "POST"
        else httpx.Response(200, json={"task_status": "SUCCEED", "output_images": ["https://oss.example/o.png"]}))
    responses["https://oss.example/"] = httpx.Response(200, content=_png())
    _, tag = imagegen.generate(Image.new("RGB", (500, 500)), "T 恤", "top")
    assert tag.startswith("ai:modelscope:")
    assert sum(1 for c in calls if c.url.host in settings.ark_base_url) == n_ark
    # 都失败 → 报最后一个错误
    responses[settings.modelscope_base_url] = httpx.Response(429, json={})
    responses[settings.ark_base_url] = httpx.Response(401, json={})
    with pytest.raises(imagegen.ImageGenError, match="火山方舟"):
        imagegen.generate(Image.new("RGB", (500, 500)), "T 恤", "top")


def test_ark_request_and_b64_response(settings, monkeypatch, fake_http):
    calls, responses = fake_http
    monkeypatch.setattr(settings, "ark_api_key", "ark-key")
    responses[settings.ark_base_url] = httpx.Response(
        200, json={"model": "m", "data": [{"b64_json": base64.b64encode(_png()).decode()}]})
    img, tag = imagegen.generate(Image.new("RGB", (200, 300), "red"), "红色连衣裙", "dress")
    assert img.size == (640, 640) and tag == f"ai:ark:{settings.ark_image_model}"
    req = calls[0]
    assert req.url.path.endswith("/images/generations")
    assert req.headers["Authorization"] == "Bearer ark-key"
    body = json.loads(req.content)
    assert body["model"] == settings.ark_image_model and body["watermark"] is False
    assert body["response_format"] == "b64_json"
    assert body["image"].startswith("data:image/jpeg;base64,")
    assert "红色连衣裙" in body["prompt"] and "白色背景" in body["prompt"]
    # 小图会被放大到接口要求的最短边以上
    sent = Image.open(io.BytesIO(base64.b64decode(body["image"].split(",", 1)[1])))
    assert min(sent.size) >= imagegen.MIN_INPUT_SIDE


def test_dashscope_request_and_url_response(settings, monkeypatch, fake_http):
    calls, responses = fake_http
    monkeypatch.setattr(settings, "dashscope_api_key", "ds-key")
    responses[settings.dashscope_base_url] = httpx.Response(200, json={
        "output": {"choices": [{"message": {"role": "assistant", "content": [{"image": "https://oss.example/x.png"}]}}]}})
    responses["https://oss.example/"] = httpx.Response(200, content=_png())
    img, tag = imagegen.generate(Image.new("RGB", (800, 800), "blue"), "蓝色耳环", "accessory")
    assert tag.startswith("ai:dashscope:")
    body = json.loads(calls[0].content)
    content = body["input"]["messages"][0]["content"]
    assert content[0]["image"].startswith("data:image/jpeg;base64,") and "蓝色耳环" in content[1]["text"]
    assert body["parameters"]["watermark"] is False and body["parameters"]["n"] == 1
    assert calls[1].url.host == "oss.example"


def test_modelscope_async_task(settings, monkeypatch, fake_http):
    calls, responses = fake_http
    monkeypatch.setattr(settings, "modelscope_api_key", "ms-key")
    monkeypatch.setattr(imagegen.time, "sleep", lambda _: None)
    assert imagegen.backend() == "modelscope"
    polls = iter(["PENDING", "RUNNING", "SUCCEED"])

    def task(req):
        if req.method == "POST":
            return httpx.Response(200, json={"task_id": "t1", "request_id": "r"})
        st = next(polls)
        return httpx.Response(200, json={"task_status": st, "output_images": ["https://oss.example/o.png"] if st == "SUCCEED" else []})
    responses[settings.modelscope_base_url] = task
    responses["https://oss.example/"] = httpx.Response(200, content=_png())
    img, tag = imagegen.generate(Image.new("RGB", (600, 600)), "黑白格纹乐福鞋", "shoes")
    assert tag == "ai:modelscope:Qwen/Qwen-Image-Edit-2511"
    sub = calls[0]
    assert sub.url.path.endswith("/images/generations") and sub.headers["X-ModelScope-Async-Mode"] == "true"
    body = json.loads(sub.content)
    assert body["model"] == "Qwen/Qwen-Image-Edit-2511" and body["image_url"][0].startswith("data:image/jpeg;base64,")
    assert "size" not in body
    assert calls[1].url.path.endswith("/tasks/t1") and calls[1].headers["X-ModelScope-Task-Type"] == "image_generation"
    assert len(calls) == 5  # 提交 + 3 次轮询 + 下载

    polls2 = iter(["FAILED"])
    responses[settings.modelscope_base_url] = lambda req: (
        httpx.Response(200, json={"task_id": "t2"}) if req.method == "POST"
        else httpx.Response(200, json={"task_status": next(polls2), "errors": {"message": "content moderation"}}))
    with pytest.raises(imagegen.ImageGenError, match="content moderation"):
        imagegen.generate(Image.new("RGB", (600, 600)), "x", "top")
    responses[settings.modelscope_base_url] = httpx.Response(429, json={})
    with pytest.raises(imagegen.ImageGenError, match="免费额度"):
        imagegen.generate(Image.new("RGB", (600, 600)), "x", "top")


def test_prompt_excludes_other_items_and_fit_square():
    p = imagegen.build_prompt("白色中筒袜", "accessory", ["黑白格纹乐福鞋", "白色中筒袜", ""])
    assert "「黑白格纹乐福鞋」" in p and "不要画出来" in p and p.count("白色中筒袜") == 1
    assert "照片里还有" not in imagegen.build_prompt("T 恤", "top")
    img = Image.new("RGB", (1000, 1000), "white")
    img.paste(Image.new("RGB", (100, 200), (20, 20, 20)), (450, 400))
    out = imagegen.fit_square(img)
    import numpy as np
    a = np.asarray(out)
    ys, xs = np.nonzero(a.min(axis=2) < 128)
    assert out.size == (1024, 1024) and (ys.max() - ys.min()) > 800  # 单品被放大到占满画面


def test_errors_are_reported(settings, monkeypatch, fake_http):
    calls, responses = fake_http
    monkeypatch.setattr(settings, "ark_api_key", "bad")
    responses[settings.ark_base_url] = httpx.Response(401, json={"error": {"message": "auth"}})
    with pytest.raises(imagegen.ImageGenError, match="密钥无效"):
        imagegen.generate(Image.new("RGB", (500, 500)), "x", "top")
    responses[settings.ark_base_url] = httpx.Response(400, json={"error": {"code": "InvalidParameter", "message": "bad size"}})
    with pytest.raises(imagegen.ImageGenError, match="400 bad size"):
        imagegen.generate(Image.new("RGB", (500, 500)), "x", "top")


def _wait_gen(client, h, pid, timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        body = client.get(f"/parse/{pid}", headers=h).json()
        if all(i["gen_status"] != "pending" for i in body["items"]):
            return body
        time.sleep(0.1)
    raise AssertionError("generation did not finish")


def test_parse_generates_product_images_and_keeps_photo(client, user, monkeypatch, settings):
    h, *_ = user
    monkeypatch.setattr(settings, "ark_api_key", "ark-key")
    monkeypatch.setattr(outfit.llm, "is_configured", lambda: True)
    monkeypatch.setattr(outfit, "detect", lambda bgr, mode: ([
        {"category": "top", "color": "red", "description": "红色条纹 T 恤", "description_en": "Red tee",
         "box": (30, 30, 750, 710)},
        {"category": "bag", "color": "navy", "description": "藏青色手提包", "description_en": "Navy tote",
         "box": (780, 715, 980, 980)},
    ], "fake:model"))

    def no_item_llm(bgr, mask):
        raise outfit.LLMRecognitionError("offline")
    monkeypatch.setattr(outfit.llm, "recognize", no_item_llm)
    seen = []

    def fake_generate(crop, desc, cat, others=()):
        seen.append((desc, cat, crop.size))
        assert desc not in others and len(others) == 1
        if cat == "bag":
            raise imagegen.ImageGenError("火山方舟 API 返回错误 400 bad")
        # 白底上的一件"商品"
        img = Image.new("RGB", (1024, 1024), "white")
        Image.Image.paste(img, Image.new("RGB", (600, 700), (200, 30, 40)), (212, 162))
        return img, "ai:ark:test-model"
    monkeypatch.setattr(imagegen, "generate", fake_generate)

    body = client.post("/parse", headers=h, data={"mode": "outfit"},
                       files={"file": ("look.jpg", to_bytes(flatlay()), "image/jpeg")}).json()
    assert body["imagegen"].startswith("ark:")
    pid = body["parse_id"]
    done = _wait_gen(client, h, pid)
    st = {i["category"]: i for i in done["items"]}
    assert st["top"]["gen_status"] == "done"
    assert st["bag"]["gen_status"] == "failed" and "400" in st["bag"]["gen_error"]
    en = client.get(f"/parse/{pid}", headers={**h, "Accept-Language": "en"}).json()
    assert any("Volcengine" in (i["gen_error"] or "") for i in en["items"])
    assert sorted(c for _, c, _ in seen) == ["bag", "top"]

    # 失败的那件可以重试；这次让它成功
    def ok(crop, desc, cat, others=()):
        return Image.new("RGB", (512, 512), "white"), "ai:ark:test-model"
    monkeypatch.setattr(imagegen, "generate", ok)
    bag = next(i["index"] for i in done["items"] if i["category"] == "bag")
    assert client.post(f"/parse/{pid}/regenerate/{bag}", headers=h).status_code == 200
    again = _wait_gen(client, h, pid)
    assert all(i["gen_status"] == "done" for i in again["items"])
    assert client.post(f"/parse/{pid}/regenerate/99", headers=h).status_code == 422
    # 再让它失败一次，验证失败件确认时退回直接抠图
    monkeypatch.setattr(imagegen, "generate", fake_generate)
    client.post(f"/parse/{pid}/regenerate/{bag}", headers=h)
    _wait_gen(client, h, pid)

    out = client.post(f"/parse/{pid}/confirm", headers=h, json={"indices": [0, 1]}).json()
    wait_jobs()
    items = [client.get(f"/clothes/{a['clothes_id']}", headers=h).json() for a in out["accepted"]]
    gen = next(c for c in items if c["category"] == "top")
    assert gen["image_origin"] == "ai:ark:test-model"
    assert "source" in gen["images"] and "original" in gen["images"]
    assert gen["name"] == "红色条纹 T 恤"
    assert client.get(gen["images"]["source"], headers=h).status_code == 200
    # 生成失败的单品退回直接抠图
    cut = next(c for c in items if c["category"] == "bag")
    assert cut["image_origin"] is None and cut["segmentation_method"] == "outfit"


def test_confirm_waits_for_pending_generation(client, user, monkeypatch, settings):
    import threading
    h, *_ = user
    monkeypatch.setattr(settings, "ark_api_key", "ark-key")
    monkeypatch.setattr(outfit.llm, "is_configured", lambda: True)
    monkeypatch.setattr(outfit, "detect", lambda bgr, mode: ([
        {"category": "top", "color": "red", "description": "T 恤", "description_en": "", "box": (30, 30, 750, 710)},
    ], "fake:model"))
    gate = threading.Event()

    def slow(crop, desc, cat, others=()):
        gate.wait(10)
        return Image.new("RGB", (512, 512), "white"), "ai:ark:x"
    monkeypatch.setattr(imagegen, "generate", slow)
    pid = client.post("/parse", headers=h, data={"mode": "flat"},
                      files={"file": ("a.jpg", to_bytes(flatlay()), "image/jpeg")}).json()["parse_id"]
    r = client.post(f"/parse/{pid}/confirm", headers=h, json={"indices": [0]})
    assert r.status_code == 409
    gate.set()
    _wait_gen(client, h, pid)
    assert client.delete(f"/parse/{pid}", headers=h).status_code == 204


def test_new_columns_added_to_old_database(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from app import database
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE clothes (id INTEGER PRIMARY KEY, user_id INTEGER, name VARCHAR(120))"))
    old = database.engine
    database.engine = eng
    try:
        database._add_missing_columns()
    finally:
        database.engine = old
    cols = {c["name"] for c in inspect(eng).get_columns("clothes")}
    assert {"source_image", "image_origin", "cutout_image"} <= cols
