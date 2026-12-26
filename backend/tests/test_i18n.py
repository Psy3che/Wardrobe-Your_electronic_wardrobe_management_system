"""界面语言：后端提示文字按 Accept-Language 翻译。"""
from app import i18n
from tests.conftest import garment_image, to_bytes, upload, wait_jobs

EN = {"Accept-Language": "en"}


def test_translate_templates_and_fragments():
    t = i18n.translate
    assert t("衣物不存在") == "Item not found"
    assert t("黑色与蓝色为邻近色，过渡自然") == "black and blue are analogous colors that blend naturally"
    assert t("全身为中性色（黑色、白色），稳妥耐看") == "All neutral colors (black, white): a safe, timeless look"
    assert t("部分阶段失败：衣物分割、属性识别") == "Some steps failed: Segmentation, Recognition"
    assert t("AI 识别暂不可用（DeepSeek API 密钥无效），已改用本地算法") == \
        "AI recognition unavailable (DeepSeek API key is invalid); used the local algorithm instead"
    assert t("没有收录的文字") == "没有收录的文字"


def test_every_template_has_matching_placeholders():
    for zh, en in i18n.EN.items():
        assert set(i18n._PLACEHOLDER.findall(zh)) == set(i18n._PLACEHOLDER.findall(en)), zh


def test_accept_language_parsing():
    assert i18n.parse_accept_language("en-US,en;q=0.9") == "en"
    assert i18n.parse_accept_language("zh-CN") == "zh"
    assert i18n.parse_accept_language(None) == "zh"


def test_error_messages_follow_language(client, user):
    h, *_ = user
    assert client.get("/clothes/999999", headers=h).json()["detail"] == "衣物不存在"
    assert client.get("/clothes/999999", headers={**h, **EN}).json()["detail"] == "Item not found"


def test_notice_and_name_in_english(client, user):
    h, *_ = user
    r = upload(client, {**h, **EN}, to_bytes(garment_image()))
    cid = r["clothes_id"]
    wait_jobs()
    item = client.get(f"/clothes/{cid}", headers={**h, **EN}).json()
    assert item["name"] and not any("\u4e00" <= ch <= "\u9fff" for ch in item["name"])
    notice = item["processing_notice"] or ""
    assert not any("\u4e00" <= ch <= "\u9fff" for ch in notice), notice


def test_privacy_page_language(client):
    assert "隐私说明" in client.get("/privacy").text
    assert "Privacy notice" in client.get("/privacy?lang=en").text
    assert "Privacy notice" in client.get("/privacy", headers=EN).text
