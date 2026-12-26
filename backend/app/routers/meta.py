from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ..config import get_settings
from ..i18n import SUPPORTED, parse_accept_language
from ..pipeline import imagegen, llm_recognition, recognition, segmentation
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
            "imagegen": imagegen.status(),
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
<p>部署方开启 AI 识别后，系统会把<strong>去除背景后的衣物抠图</strong>（不含原图背景、人物与位置等元数据）发送给所配置的视觉大模型服务（Anthropic 的 Claude 或 DeepSeek），用来判断类别、颜色和季节。使用「从穿搭照拆分」时，整张照片会发送给视觉大模型来找出单品；若部署方还开启了 AI 商品图，照片中每件单品所在的局部会发送给所配置的图像生成服务（火山方舟、阿里云百炼或魔搭 ModelScope），用来生成白底商品图。除此之外，原图与其他个人数据不会发送。传输内容的处理与保存遵循该服务商的 API 条款。未开启时，识别完全在本服务器上完成。</p>
<h2>访问控制</h2>
<p>所有接口均需登录令牌；图片只能通过鉴权接口读取，不存在公开直链；传输全程使用 HTTPS。</p>
<h2>保存期限与删除</h2>
<p>数据保存至你删除对应衣物或注销账户为止，最长不超过论文答辩结束后 6 个月，届时演示实例及其数据将整体销毁。你可以随时：</p>
<ul><li>删除单张图片或整件衣物（原图、中间产物与增强结果一并删除）；</li>
<li>在"设置"中导出全部个人数据（ZIP）；</li>
<li>注销账户，系统将立即清除你的全部数据与图片，不保留副本。</li></ul>
<h2>联系</h2><p>如有疑问，请通过论文作者所在学院联系。</p>
</body></html>"""


PRIVACY_HTML_EN = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Privacy notice · Digital Wardrobe</title>
<style>body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;max-width:720px;margin:40px auto;padding:0 20px;line-height:1.7;color:#222}
h1{font-size:1.6rem}h2{font-size:1.15rem;margin-top:1.8em}</style></head><body>
<h1>Digital Wardrobe · Privacy notice</h1>
<p>This system is a research prototype for the master's thesis "Design and Implementation of a Digital Wardrobe Management System with Image-Based Clothing Organization" at the Faculty of Informatics, University of Debrecen.</p>
<h2>What data we process</h2>
<ul><li>Account: your email address and a salted hash of your password (the plain-text password is never stored).</li>
<li>Clothing photos you upload, and the cutouts, masks and enhanced images made from them. The app never scans your photo library or processes images you did not submit.</li>
<li>Labels you enter or correct, your outfits and your wear log.</li>
<li>Processing logs: the model versions, parameters and timing of each image job, kept for reproducibility and for the thesis.</li></ul>
<h2>How the data is used</h2>
<p>Only to provide wardrobe organization, search, outfit suggestions and usage statistics, and, anonymized and aggregated, to evaluate the algorithms. It is not used for advertising or any commercial purpose.</p>
<h2>AI attribute recognition</h2>
<p>If the operator turns on AI recognition, the <strong>background-removed garment cutout</strong> (without the original background, people or metadata such as location) is sent to the configured vision model service (Anthropic's Claude or DeepSeek) to determine category, color and season. When you use "Split an outfit photo", the whole photo is sent to the vision model to find the items; if the operator has also turned on AI product shots, the region of the photo around each item is sent to the configured image generation service (Volcengine Ark, Alibaba Model Studio or ModelScope) to create a product shot on white. Apart from that, original photos and other personal data are not sent. The provider processes and stores what it receives under its API terms. When AI recognition is off, recognition runs entirely on this server.</p>
<h2>Access control</h2>
<p>Every API call requires a sign-in token. Images can only be read through authenticated endpoints; there are no public links. All traffic uses HTTPS.</p>
<h2>Retention and deletion</h2>
<p>Data is kept until you delete the item or your account, and at most six months after the thesis defense, when the demo instance and all its data are destroyed. At any time you can:</p>
<ul><li>delete a single image or a whole item (the original, intermediate and enhanced images are deleted together);</li>
<li>export all your data as a ZIP under "Me";</li>
<li>delete your account, which immediately erases all your data and images with no copies kept.</li></ul>
<h2>Contact</h2><p>For questions, contact the thesis author through the faculty.</p>
</body></html>"""


@router.get("/privacy", response_class=HTMLResponse, summary="隐私说明页面（公开访问）")
def privacy(request: Request, lang: Optional[str] = None):
    lang = lang if lang in SUPPORTED else parse_accept_language(request.headers.get("accept-language"))
    return PRIVACY_HTML_EN if lang == "en" else PRIVACY_HTML
