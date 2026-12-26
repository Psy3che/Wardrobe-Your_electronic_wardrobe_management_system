"""穿搭照 / 平铺图拆分：拆分 -> 预览 -> 勾选入库。"""
import numpy as np
from PIL import Image, ImageDraw

from app import storage
from app.pipeline import outfit
from tests.conftest import garment_image, to_bytes, wait_jobs


def flatlay() -> Image.Image:
    """合成平铺图：一件红色 T 恤 + 一个蓝色方包，放在同一块浅色背景上。"""
    img = garment_image(size=1000, shift=(-110, -110))  # T 恤约占 x 40–740、y 40–700
    d = ImageDraw.Draw(img)
    d.rectangle([790, 790, 970, 970], fill=(40, 60, 160))
    d.arc([820, 720, 940, 840], 180, 360, fill=(40, 60, 160), width=12)
    return img


def _parse(client, h, img, mode="flat"):
    return client.post("/parse", headers=h, data={"mode": mode},
                       files={"file": ("look.jpg", to_bytes(img), "image/jpeg")})


def test_flatlay_split_preview_and_confirm(client, user):
    h, *_ = user
    r = _parse(client, h, flatlay())
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["detector"] == "local" and len(body["items"]) >= 2
    pid = body["parse_id"]
    pv = client.get(f"/parse/{pid}/preview/0", headers=h)
    assert pv.status_code == 200 and pv.headers["content-type"] == "image/jpeg"
    assert client.get(f"/parse/{pid}/source", headers=h).status_code == 200

    out = client.post(f"/parse/{pid}/confirm", headers=h, json={"indices": [0, 1]})
    assert out.status_code == 202, out.text
    ids = [a["clothes_id"] for a in out.json()["accepted"]]
    assert len(ids) == 2
    wait_jobs()
    for cid in ids:
        c = client.get(f"/clothes/{cid}", headers=h).json()
        assert c["processing_status"] == "done", c
        assert c["segmentation_method"] == "flatlay"
        assert c["images"].get("cutout")
    # 确认后草稿清除，种子蒙版用完即删
    assert client.get(f"/parse/{pid}/preview/0", headers=h).status_code == 404
    udir = storage.user_dir(client.get("/auth/me", headers=h).json()["id"])
    assert not list(udir.glob("*_seed.png"))


def test_parse_is_private_and_discardable(client, user):
    h, *_ = user
    pid = _parse(client, h, flatlay()).json()["parse_id"]
    other = client.post("/auth/register", json={"email": "parse-intruder@example.com", "password": "s3cret-pass"}).json()
    oh = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get(f"/parse/{pid}/preview/0", headers=oh).status_code == 404
    assert client.post(f"/parse/{pid}/confirm", headers=oh, json={"indices": [0]}).status_code == 404
    assert client.get("/parse/../../etc/preview/0", headers=h).status_code == 404
    assert client.post(f"/parse/{pid}/confirm", headers=h, json={"indices": [99]}).status_code == 422
    assert client.delete(f"/parse/{pid}", headers=h).status_code == 204
    assert client.get(f"/parse/{pid}/source", headers=h).status_code == 404


def test_parse_rejects_bad_files(client, user):
    h, *_ = user
    r = client.post("/parse", headers=h, files={"file": ("x.jpg", b"not an image", "image/jpeg")})
    assert r.status_code == 422
    assert client.post("/parse", headers={}, files={"file": ("x.jpg", b"x", "image/jpeg")}).status_code == 401


def test_ai_detection_boxes_and_hints(client, user, monkeypatch):
    """AI 返回的外接框用于抠图，类别与描述作为识别先验和默认名称。"""
    h, *_ = user
    monkeypatch.setattr(outfit.llm, "is_configured", lambda: True)
    monkeypatch.setattr(outfit, "detect", lambda bgr, mode: ([
        {"category": "top", "color": "red", "description": "红色条纹 T 恤", "description_en": "Red striped tee",
         "box": (30, 30, 750, 710)},
        {"category": "bag", "color": "navy", "description": "藏青色手提包", "description_en": "Navy tote",
         "box": (780, 715, 980, 980)},
    ], "fake:model"))

    def no_item_llm(bgr, mask):  # 单品识别阶段的 AI 不可用：应改用拆分时得到的类别与描述
        raise outfit.LLMRecognitionError("offline")
    monkeypatch.setattr(outfit.llm, "recognize", no_item_llm)
    body = _parse(client, h, flatlay()).json()
    assert body["detector"] == "fake:model"
    assert [i["category"] for i in body["items"]] == ["top", "bag"]
    bag = body["items"][1]
    assert bag["box"][0] >= 770 and bag["box"][1] >= 700
    out = client.post(f"/parse/{body['parse_id']}/confirm", headers=h, json={"indices": [1]}).json()
    wait_jobs()
    c = client.get(f"/clothes/{out['accepted'][0]['clothes_id']}", headers=h).json()
    assert c["category"] == "bag" and c["name"] == "藏青色手提包"


def test_ai_failure_falls_back_to_local(client, user, monkeypatch):
    h, *_ = user
    monkeypatch.setattr(outfit.llm, "is_configured", lambda: True)

    def boom(bgr, mode):
        raise outfit.LLMRecognitionError("DeepSeek API 密钥无效")
    monkeypatch.setattr(outfit, "detect", boom)
    body = _parse(client, h, flatlay()).json()
    assert body["detector"] == "local" and body["items"]
    assert any("AI 识别暂不可用" in n for n in body["notes"])
    en = _parse(client, {**h, "Accept-Language": "en"}, flatlay()).json()
    assert any("AI recognition unavailable" in n for n in en["notes"])


def test_local_outfit_uses_cloth_classes():
    labels = np.zeros((400, 300), np.uint8)
    labels[40:200, 60:240] = outfit.UPPER
    labels[200:380, 80:220] = outfit.LOWER
    pieces = outfit._local_outfit(np.zeros((400, 300, 3), np.uint8), labels)
    assert [p.category for p in pieces] == ["top", None]
    assert pieces[0].box[1] < pieces[1].box[1]
