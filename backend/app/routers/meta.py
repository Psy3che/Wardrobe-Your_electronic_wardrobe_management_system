from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from ..config import get_settings
from ..pipeline import llm_recognition, recognition, segmentation
from ..vocab import CATEGORIES, COLOR_NAMES, PALETTE, SEASONS

router = APIRouter(tags=["meta"])


@router.get("/health", summary="健康检查")
def health():
    return {"status": "ok"}


@router.get("/meta", summary="词表与当前算法配置（无需鉴权）")
def meta():
    s = get_settings()
    return {
        "categories": CATEGORIES,
        "seasons": SEASONS,
        "colors": {k: {"name": COLOR_NAMES[k], "hex": "#{:02x}{:02x}{:02x}".format(*PALETTE[k])} for k in PALETTE},
        "pipeline": {
            "segmentation_backends": segmentation.available_backends(),
            "enhance_tier": s.enhance_tier,
            "inpaint_backend": s.inpaint_backend,
            "recognizer": llm_recognition.status(),
            "local_category_model": "resnet50" if recognition.resnet_available() else recognition.HEURISTIC_VERSION,
            "confidence_threshold": s.confidence_threshold,
        },
        "limits": {"max_upload_mb": s.max_upload_mb, "max_batch_files": s.max_batch_files},
    }


PRIVACY_HTML = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>隐私说明 · 数字衣橱</title>
<style>body{font-family:system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;max-width:720px;margin:40px auto;padding:0 20px;line-height:1.7;color:#222}
h1{font-size:1.6rem}h2{font-size:1.15rem;margin-top:1.8em}</style></head><body>
<h1>数字衣橱 · 隐私说明</h1>
<p>本系统是德布勒森大学信息学院硕士论文《Design and Implementation of a Digital Wardrobe Management System with Image-Based Clothing Organization》的研究原型。</p>
<h2>我们处理哪些数据</h2>
<ul><li>账户：邮箱与加盐哈希后的密码（不保存明文密码）。</li>
<li>你主动上传的衣物照片，以及由此生成的去背景图、蒙版与增强图。系统不会扫描你的设备相册，也不处理你未提交的图片。</li>
<li>你填写或校正的标签、穿搭组合与穿着打卡记录。</li>
<li>处理日志：每次图像处理所用的模型版本、参数与时间，用于复现与论文说明。</li></ul>
<h2>数据用途</h2>
<p>仅用于为你提供衣物整理、检索、搭配推荐与使用统计功能，以及（在匿名、汇总的前提下）评估算法效果。不用于广告，不涉及任何商业用途。</p>
<h2>AI 属性识别</h2>
<p>部署方开启 AI 识别后，系统会把<strong>去除背景后的衣物抠图</strong>（不含原图背景、人物与位置等元数据）发送给所配置的视觉大模型服务（Anthropic 的 Claude 或 DeepSeek），用来判断类别、颜色和季节，仅此一项会向第三方传输数据。原图与其他个人数据不会发送。传输内容的处理与保存遵循该服务商的 API 条款。未开启时，识别完全在本服务器上完成。</p>
<h2>访问控制</h2>
<p>所有接口均需登录令牌；图片只能通过鉴权接口读取，不存在公开直链；传输全程使用 HTTPS。</p>
<h2>保存期限与删除</h2>
<p>数据保存至你删除对应衣物或注销账户为止，最长不超过论文答辩结束后 6 个月，届时演示实例及其数据将整体销毁。你可以随时：</p>
<ul><li>删除单张图片或整件衣物（原图、中间产物与增强结果一并删除）；</li>
<li>在"设置"中导出全部个人数据（ZIP）；</li>
<li>注销账户，系统将立即清除你的全部数据与图片，不保留副本。</li></ul>
<h2>联系</h2><p>如有疑问，请通过论文作者所在学院联系。</p>
</body></html>"""


@router.get("/privacy", response_class=HTMLResponse, summary="隐私说明页面（公开访问）")
def privacy():
    return PRIVACY_HTML
