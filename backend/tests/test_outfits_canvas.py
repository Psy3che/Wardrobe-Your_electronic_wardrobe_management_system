import io

import pytest
from PIL import Image

from .conftest import garment_image, to_bytes, upload, wait_jobs


@pytest.fixture
def item(client, user):
    headers = user[0]
    cid = upload(client, headers, to_bytes(garment_image()))["clothes_id"]
    wait_jobs()
    return headers, cid


def _png(color=(200, 180, 250)):
    buf = io.BytesIO()
    Image.new("RGB", (300, 400), color).save(buf, "PNG")
    return buf.getvalue()


def test_canvas_and_cover_roundtrip(client, item):
    auth, sample_item = item
    canvas = {"version": 1, "background": "#EAE4FF", "items": [{"clothes_id": sample_item, "x": 0.5, "y": 0.4, "scale": 1.2, "rotation": 0.1}]}
    r = client.post("/outfits", json={"name": "画布搭配", "clothes_ids": [sample_item], "canvas": canvas}, headers=auth)
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["canvas"] == canvas and o["cover"] is None

    r = client.put(f"/outfits/{o['id']}/cover", files={"file": ("c.png", _png(), "image/png")}, headers=auth)
    assert r.status_code == 200, r.text
    cover = r.json()["cover"]
    assert cover.startswith(f"/outfits/{o['id']}/cover")

    r = client.get(cover, headers=auth)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert client.get(cover).status_code == 401

    canvas["background"] = "#FFFFFF"
    r = client.patch(f"/outfits/{o['id']}", json={"canvas": canvas}, headers=auth)
    assert r.json()["canvas"]["background"] == "#FFFFFF"

    assert client.delete(f"/outfits/{o['id']}", headers=auth).status_code == 204


def test_cover_rejects_non_image_and_other_users(client, item):
    auth, sample_item = item
    r = client.post("/auth/register", json={"email": "canvas-other@example.com", "password": "s3cret-pass"})
    other_auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
    o = client.post("/outfits", json={"name": "x", "clothes_ids": [sample_item]}, headers=auth).json()
    r = client.put(f"/outfits/{o['id']}/cover", files={"file": ("c.png", b"not an image", "image/png")}, headers=auth)
    assert r.status_code == 400
    r = client.put(f"/outfits/{o['id']}/cover", files={"file": ("c.png", _png(), "image/png")}, headers=other_auth)
    assert r.status_code == 404
