"""接口集成测试：覆盖规格表10 的全部接口与表12 的演示场景。"""
import io
import zipfile

from app import storage
from app.config import get_settings
from tests.conftest import degrade, garment_image, to_bytes, upload, wait_jobs


# ------------------------------------------------------------------ FR-01 鉴权
def test_register_login_refresh_logout(client):
    r = client.post("/auth/register", json={"email": "Auth@Example.com", "password": "password123"})
    assert r.status_code == 201
    tokens = r.json()
    assert client.post("/auth/register", json={"email": "auth@example.com", "password": "password123"}).status_code == 409
    assert client.post("/auth/register", json={"email": "x@example.com", "password": "short"}).status_code == 422
    assert client.post("/auth/login", json={"email": "auth@example.com", "password": "wrong-pass"}).status_code == 401
    r = client.post("/auth/login", json={"email": "auth@example.com", "password": "password123"})
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/auth/me", headers=h).json()["email"] == "auth@example.com"
    # 刷新
    r = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    # 访问令牌不能当刷新令牌用
    assert client.post("/auth/refresh", json={"refresh_token": tokens["access_token"]}).status_code == 401
    # 退出后旧刷新令牌失效
    assert client.post("/auth/logout", headers=h).status_code == 204
    assert client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401


def test_password_is_hashed(client, user):
    from app.database import SessionLocal
    from app.models import User
    _, email, pw = user
    with SessionLocal() as db:
        u = db.query(User).filter_by(email=email).one()
        assert pw not in u.password_hash and u.password_hash.startswith("$2")


def test_protected_endpoints_require_token(client):
    for method, path in [("get", "/clothes"), ("get", "/clothes/1"), ("get", "/outfits"), ("get", "/stats"),
                         ("post", "/outfits/recommend"), ("get", "/jobs/1"), ("get", "/clothes/1/image/original"),
                         ("get", "/account/export")]:
        assert getattr(client, method)(path).status_code == 401, path
    assert client.get("/clothes", headers={"Authorization": "Bearer garbage"}).status_code == 401
    # 公开接口
    assert client.get("/health").status_code == 200
    assert "隐私" in client.get("/privacy").text


# ------------------------------------------------------------------ 演示场景（表12）
def test_scenario_clear_garment(client, user):
    h, *_ = user
    acc = upload(client, h, to_bytes(garment_image()))
    wait_jobs()
    job = client.get(f"/jobs/{acc['job_id']}", headers=h).json()
    assert job["status"] == "succeeded", job
    assert set(job["stage_results"]) == {"validate", "quality", "segmentation", "enhancement", "recognition", "persist"}
    assert job["model_version"]["segmentation"]
    item = client.get(f"/clothes/{acc['clothes_id']}", headers=h).json()
    assert item["quality_status"] == "pass"
    assert item["color"] == "red"
    assert item["category"] and item["season"]
    assert item["enhancement_mode"] == "none"  # 达标图直接入库
    assert {"original", "cutout", "mask", "thumb"} <= set(item["images"])
    r = client.get(item["images"]["cutout"], headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"


def test_scenario_blurry_garment_enhanced(client, user):
    h, *_ = user
    acc = upload(client, h, to_bytes(degrade(garment_image(color=(40, 110, 210)))))
    wait_jobs()
    item = client.get(f"/clothes/{acc['clothes_id']}", headers=h).json()
    assert item["quality_status"] == "enhance"
    job = client.get(f"/jobs/{acc['job_id']}", headers=h).json()
    assert item["enhancement_mode"] in ("basic", "full", "basic_fallback"), job["stage_results"]
    assert "enhanced" in item["images"]
    assert item["color"] == "blue"
    assert item["recognition_confidence"]["color"] >= get_settings().confidence_threshold
    assert job["stage_results"]["enhancement"]["fidelity"]["basic"]["passed"]


def test_scenario_occluded_garment_recapture(client, user):
    h, *_ = user
    acc = upload(client, h, to_bytes(garment_image(shift=(-320, -220))))
    wait_jobs()
    item = client.get(f"/clothes/{acc['clothes_id']}", headers=h).json()
    assert item["quality_status"] == "recapture"
    assert item["enhancement_mode"] == "none"  # 不执行生成式修复
    assert "enhanced" not in item["images"]
    assert "重拍" in item["processing_notice"]


def test_scenario_manual_label_correction(client, user):
    h, *_ = user
    acc = upload(client, h, to_bytes(garment_image()), category="outerwear")  # 误标为外套
    wait_jobs()
    cid = acc["clothes_id"]
    assert client.get(f"/clothes/{cid}", headers=h).json()["category"] == "outerwear"
    assert [i["id"] for i in client.get("/clothes?category=outerwear", headers=h).json()["items"]] == [cid]
    r = client.patch(f"/clothes/{cid}", headers=h, json={"category": "top", "brand": "Uniqlo", "note": "常穿"})
    assert r.status_code == 200 and r.json()["category"] == "top"
    assert "category" not in r.json()["pending_fields"]
    assert client.get("/clothes?category=outerwear", headers=h).json()["total"] == 0
    assert [i["id"] for i in client.get("/clothes?category=top", headers=h).json()["items"]] == [cid]
    assert client.get("/clothes?q=uniqlo", headers=h).json()["total"] == 1
    assert client.patch(f"/clothes/{cid}", headers=h, json={"category": "spaceship"}).status_code == 422
    st = client.get("/stats", headers=h).json()
    assert st["recognition"]["corrections_by_field"] == {"category": 1}
    # 重新处理不会覆盖用户确认过的字段
    job = client.post(f"/clothes/{cid}/reprocess", headers=h, json={"stages": ["segmentation"]}).json()
    wait_jobs()
    assert client.get(f"/jobs/{job['id']}", headers=h).json()["status"] == "succeeded"
    assert client.get(f"/clothes/{cid}", headers=h).json()["category"] == "top"


def test_confirm_pending_label(client, user):
    h, *_ = user
    acc = upload(client, h, to_bytes(garment_image()))
    wait_jobs()
    cid = acc["clothes_id"]
    item = client.get(f"/clothes/{cid}", headers=h).json()
    assert "category" in item["pending_fields"]
    assert client.get("/clothes?pending=true", headers=h).json()["total"] == 1
    r = client.patch(f"/clothes/{cid}", headers=h, json={"confirm": ["category", "season"]})
    assert r.json()["pending_fields"] == [f for f in item["pending_fields"] if f not in ("category", "season")]


# ------------------------------------------------------------------ 上传、重处理、删除
def test_batch_upload_with_invalid_file(client, user):
    h, *_ = user
    files = [
        ("files", ("ok1.jpg", to_bytes(garment_image()), "image/jpeg")),
        ("files", ("bad.txt", b"hello", "text/plain")),
        ("files", ("ok2.png", to_bytes(garment_image(color=(40, 140, 60)), "PNG"), "image/png")),
    ]
    r = client.post("/clothes/upload", headers=h, files=files)
    assert r.status_code == 202
    body = r.json()
    assert len(body["accepted"]) == 2 and body["rejected"][0]["filename"] == "bad.txt"
    wait_jobs()
    assert client.get("/clothes", headers=h).json()["total"] == 2
    r = client.post("/clothes/upload", headers=h, files=[("files", ("bad.txt", b"x", "text/plain"))])
    assert r.status_code == 422


def test_reprocess_with_box_and_enhancement(client, user):
    h, *_ = user
    acc = upload(client, h, to_bytes(garment_image()))
    wait_jobs()
    cid = acc["clothes_id"]
    before = client.get(f"/clothes/{cid}", headers=h).json()
    job = client.post(f"/clothes/{cid}/reprocess", headers=h,
                      json={"stages": ["segmentation"], "box": [100, 100, 700, 680]}).json()
    wait_jobs()
    after = client.get(f"/clothes/{cid}", headers=h).json()
    assert after["segmentation_method"].endswith("+box")
    assert after["images"]["cutout"] != before["images"]["cutout"]
    # 旧文件已删除，不留副本
    files = list(storage.user_dir(int(client.get("/auth/me", headers=h).json()["id"])).iterdir())
    assert len([f for f in files if "_cutout" in f.name]) == 1
    # 仅重新增强（强制 full 档）
    job = client.post(f"/clothes/{cid}/reprocess", headers=h, json={"stages": ["enhancement"], "tier": "full"}).json()
    wait_jobs()
    j = client.get(f"/jobs/{job['id']}", headers=h).json()
    assert j["status"] == "succeeded" and "segmentation" not in j["stage_results"]
    assert client.get(f"/clothes/{cid}", headers=h).json()["enhancement_mode"] in ("full", "basic_fallback")


def test_delete_clothes_removes_files(client, user):
    h, *_ = user
    acc = upload(client, h, to_bytes(garment_image()))
    wait_jobs()
    cid = acc["clothes_id"]
    uid = client.get("/auth/me", headers=h).json()["id"]
    assert any(storage.user_dir(uid).iterdir())
    assert client.delete(f"/clothes/{cid}", headers=h).status_code == 204
    assert not any(storage.user_dir(uid).iterdir())
    assert client.get(f"/clothes/{cid}", headers=h).status_code == 404


def test_delete_single_image(client, user):
    h, *_ = user
    acc = upload(client, h, to_bytes(degrade(garment_image())))
    wait_jobs()
    cid = acc["clothes_id"]
    r = client.delete(f"/clothes/{cid}/image/enhanced", headers=h)
    assert r.status_code == 200 and "enhanced" not in r.json()["images"]
    assert client.delete(f"/clothes/{cid}/image/cutout", headers=h).status_code == 200
    assert client.delete(f"/clothes/{cid}/image/original", headers=h).status_code == 409  # 最后一张


def test_users_are_isolated(client, user):
    h, *_ = user
    acc = upload(client, h, to_bytes(garment_image()))
    wait_jobs()
    other = client.post("/auth/register", json={"email": "intruder@example.com", "password": "password123"}).json()
    ho = {"Authorization": f"Bearer {other['access_token']}"}
    cid = acc["clothes_id"]
    assert client.get(f"/clothes/{cid}", headers=ho).status_code == 404
    assert client.get(f"/clothes/{cid}/image/original", headers=ho).status_code == 404
    assert client.get(f"/jobs/{acc['job_id']}", headers=ho).status_code == 404
    assert client.patch(f"/clothes/{cid}", headers=ho, json={"note": "x"}).status_code == 404
    assert client.delete(f"/clothes/{cid}", headers=ho).status_code == 404
    assert client.post("/outfits", headers=ho, json={"name": "x", "clothes_ids": [cid]}).status_code == 404
    assert client.get("/clothes", headers=ho).json()["total"] == 0


# ------------------------------------------------------------------ 穿搭、打卡、统计
def _wardrobe(client, h):
    spec = [((230, 230, 230), "top", "summer"), ((200, 40, 50), "top", "winter"),
            ((30, 40, 80), "pants", "all"), ((240, 240, 240), "shoes", "all"),
            ((25, 25, 25), "outerwear", "winter")]
    ids = []
    for rgb, cat, season in spec:
        acc = upload(client, h, to_bytes(garment_image(color=rgb)), category=cat)
        ids.append(acc["clothes_id"])
    wait_jobs()
    for cid, (_, _, season) in zip(ids, spec):
        client.patch(f"/clothes/{cid}", headers=h, json={"season": season})
    return ids


def test_outfits_recommend_usage_stats(client, user):
    h, *_ = user
    ids = _wardrobe(client, h)
    r = client.post("/outfits", headers=h, json={"name": "通勤", "clothes_ids": [ids[0], ids[2], ids[3]]})
    assert r.status_code == 201
    oid = r.json()["id"]
    assert len(r.json()["items"]) == 3
    assert client.patch(f"/outfits/{oid}", headers=h, json={"name": "通勤A"}).json()["name"] == "通勤A"
    assert len(client.get("/outfits", headers=h).json()) == 1

    recs = client.post("/outfits/recommend", headers=h, json={"season": "summer", "count": 2}).json()
    assert recs and all(r["reasons"] for r in recs)
    for r in recs:
        cats = {i["id"] for i in r["items"]}
        assert ids[1] not in cats and ids[4] not in cats  # 冬季单品与外套不进夏季推荐
    winter = client.post("/outfits/recommend", headers=h, json={"season": "winter", "count": 1}).json()
    assert any(i["category"] == "outerwear" for i in winter[0]["items"])
    assert any("外套" in reason for reason in winter[0]["reasons"])
    anchored = client.post("/outfits/recommend", headers=h, json={"anchor_clothes_id": ids[1], "season": "winter"}).json()
    assert all(ids[1] in {i["id"] for i in r["items"]} for r in anchored)

    assert client.post("/usage", headers=h, json={"outfit_id": oid, "occasion": "通勤"}).status_code == 201
    assert client.post("/usage", headers=h, json={"clothes_ids": [ids[0]]}).status_code == 201
    assert client.post("/usage", headers=h, json={}).status_code == 422
    top = client.get("/clothes?sort=most_worn", headers=h).json()["items"][0]
    assert top["id"] == ids[0] and top["wear_count"] == 2
    assert client.get("/clothes?min_wear=1", headers=h).json()["total"] == 3

    st = client.get("/stats?idle_days=1", headers=h).json()
    assert st["total_items"] == 5 and st["total_outfits"] == 1 and st["total_wear_logs"] == 4
    assert st["most_worn"][0]["item"]["id"] == ids[0]
    assert st["by_category"]["top"] == 2
    assert sum(st["by_season"].values()) == 5
    assert st["idle_items"] == []  # 刚入库，不足 1 天

    assert client.delete(f"/outfits/{oid}", headers=h).status_code == 204
    assert client.get("/outfits", headers=h).json() == []


def test_idle_detection(client, user):
    from datetime import timedelta
    from app.database import SessionLocal
    from app.models import Clothes, utcnow
    h, *_ = user
    acc = upload(client, h, to_bytes(garment_image()))
    wait_jobs()
    with SessionLocal() as db:
        c = db.get(Clothes, acc["clothes_id"])
        c.created_at = utcnow() - timedelta(days=90)
        db.commit()
    st = client.get("/stats", headers=h).json()
    assert st["idle_items"][0]["item"]["id"] == acc["clothes_id"] and st["idle_items"][0]["idle_days"] >= 89


# ------------------------------------------------------------------ FR-14 数据与隐私
def test_export_and_delete_account(client, user):
    h, email, pw = user
    acc = upload(client, h, to_bytes(garment_image()))
    wait_jobs()
    uid = client.get("/auth/me", headers=h).json()["id"]
    r = client.get("/account/export", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert "wardrobe.json" in names and any(n.endswith("_original.jpg") for n in names)
    assert client.request("DELETE", "/account", headers=h, json={"password": "wrong"}).status_code == 403
    assert client.request("DELETE", "/account", headers=h, json={"password": pw}).status_code == 204
    assert not (get_settings().storage_path / f"u{uid}").exists()
    assert client.get("/clothes", headers=h).status_code == 401
    assert client.post("/auth/login", json={"email": email, "password": pw}).status_code == 401


# ------------------------------------------------------------------ FR-15 演示数据
def test_demo_import(client, user):
    h, *_ = user
    r = client.post("/demo/import", headers=h)
    assert r.status_code == 200 and r.json()["imported_items"] == 12
    wait_jobs(timeout=300)
    items = client.get("/clothes?page_size=100", headers=h).json()["items"]
    assert len(items) == 12 and all(i["processing_status"] == "done" for i in items)
    assert len(client.get("/outfits", headers=h).json()) == 3
    assert client.post("/outfits/recommend", headers=h, json={"season": "autumn"}).json()


def test_meta(client):
    m = client.get("/meta").json()
    assert "top" in m["categories"] and "grabcut" in m["pipeline"]["segmentation_backends"]
