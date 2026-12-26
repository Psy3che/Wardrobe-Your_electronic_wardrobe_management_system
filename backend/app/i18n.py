"""界面语言（中文 / English）。

后端内部统一用中文生成提示文字（处理说明、错误信息、推荐理由等），客户端在请求头
``Accept-Language`` 中声明语言；当语言为英文时，``LocalizeMiddleware`` 在 JSON 响应
出口处按下表把这些字段翻译成英文。这样后台任务里预先存好的中文说明，也能在读取时
按当前语言显示。

翻译表以中文模板为键：``{名称}`` 是占位符，会匹配任意文字，并对匹配到的片段继续翻译
（例如颜色名、嵌套的错误原因）。新增中文提示时，在 ``EN`` 中补一条即可。
"""
from __future__ import annotations

import json
import re
from contextvars import ContextVar
from typing import Any, Dict, List, Pattern, Tuple

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

SUPPORTED = ("zh", "en")
DEFAULT_LANG = "zh"
current_lang: ContextVar[str] = ContextVar("current_lang", default=DEFAULT_LANG)

# 只翻译这些字段；衣物名称、备注、品牌等用户数据保持原样
LOCALIZED_KEYS = {"detail", "message", "msg", "error", "processing_notice", "reasons", "notes", "gen_error"}


def parse_accept_language(header: str | None) -> str:
    if not header:
        return DEFAULT_LANG
    for part in header.split(","):
        code = part.split(";")[0].strip().lower()
        if code.startswith("en"):
            return "en"
        if code.startswith("zh"):
            return "zh"
    return DEFAULT_LANG


VOCAB_EN: Dict[str, str] = {
    # 类别
    "上衣": "top", "裤装": "pants", "裙装": "skirt", "外套": "outerwear", "连衣裙": "dress",
    "鞋履": "shoes", "包袋": "bag", "配饰": "accessory", "单品": "item",
    # 季节
    "春": "spring", "夏": "summer", "秋": "autumn", "冬": "winter", "四季": "all seasons",
    # 颜色
    "黑色": "black", "白色": "white", "灰色": "gray", "米色": "beige", "卡其色": "khaki", "棕色": "brown",
    "红色": "red", "酒红色": "burgundy", "粉色": "pink", "橙色": "orange", "黄色": "yellow", "绿色": "green",
    "军绿色": "olive", "蓝色": "blue", "藏青色": "navy", "浅蓝色": "light blue", "紫色": "purple",
    # 流水线阶段
    "接收与校验": "Validation", "质量判定": "Quality check", "衣物分割": "Segmentation",
    "增强修复": "Enhancement", "属性识别": "Recognition", "落库建档": "Saving",
    "validate": "Validation", "persist": "Saving",
    "未知": "unknown", "超时": "timed out",
}

EN: Dict[str, str] = {
    # 鉴权与通用
    "未登录或登录已过期": "Not signed in, or your session has expired",
    "衣物不存在": "Item not found",
    "该邮箱已注册": "This email is already registered",
    "邮箱或密码错误": "Incorrect email or password",
    "刷新令牌无效或已过期，请重新登录": "Session expired, please sign in again",
    "密码错误": "Incorrect password",
    "任务不存在": "Job not found",
    "穿搭不存在": "Outfit not found",
    "记录不存在": "Record not found",
    "图片不存在": "Image not found",
    "请至少选择一件衣物或一套穿搭": "Select at least one item or outfit",
    # 上传
    "box 格式应为 x0,y0,x1,y1": "box must be x0,y0,x1,y1",
    "box 格式应为 x0,y0,x1,y1 且 x1>x0, y1>y0": "box must be x0,y0,x1,y1 with x1>x0 and y1>y0",
    "单次最多上传 {n} 张": "You can upload at most {n} images at once",
    "未知类别": "Unknown category",
    "框选提示仅适用于单张上传": "A selection box can only be used when uploading a single image",
    "所有文件均未通过校验": "None of the files passed validation",
    "原图已删除，无法重新处理": "The original image was deleted, so the item can't be reprocessed",
    "该衣物已有处理中的任务": "This item is already being processed",
    "这是该衣物的最后一张图片，如需删除请直接删除衣物": "This is the item's last image; delete the item instead",
    "未知类别，可选：{v}": "Unknown category; options: {v}",
    "未知颜色，可选：{v}": "Unknown color; options: {v}",
    "未知季节，可选：{v}": "Unknown season; options: {v}",
    "文件为空": "The file is empty",
    "文件超过 {n} MB 上限": "The file exceeds the {n} MB limit",
    "无法识别的图片文件": "Unrecognized image file",
    "不支持的图片格式 {fmt}，请上传 JPEG/PNG/WEBP": "Unsupported image format {fmt}; please upload JPEG/PNG/WEBP",
    "图片过小（最短边需 ≥ {n}px）": "Image too small (shortest side must be ≥ {n}px)",
    # 质量判定
    "衣物主体不完整（被遮挡、超出画面或只拍到局部）": "The garment is incomplete (covered, cut off by the frame, or only partly shown)",
    "画面严重过曝，细节已丢失": "Severely overexposed; detail is lost",
    "综合质量过低，无法可靠复原": "Overall quality too low to restore reliably",
    "清晰度偏低": "Low sharpness",
    "光照或对比度异常": "Unusual lighting or contrast",
    "综合质量一般，建议增强": "Average quality; enhancement recommended",
    "质量指标计算异常": "Quality metrics could not be computed",
    "主体不完整": "the garment is incomplete",
    # 分割
    "框选区域过小": "The selected area is too small",
    "未检出衣物主体": "No garment detected",
    "分割结果为空": "Segmentation result is empty",
    "检出 {n} 个衣物候选，已保留最显著的主体；如不正确请框选目标后重新分割":
        "Found {n} candidate garments and kept the most prominent one; if that's wrong, draw a box around the item and segment again",
    "{backend} 分割失败（{e}），已降级": "{backend} segmentation failed ({e}); fell back to another method",
    "自动分割不可用，请手动框选衣物区域": "Automatic segmentation is unavailable; please draw a box around the garment",
    # 增强
    "蒙版过小，无法校验": "Mask too small to verify",
    "基础增强不可用（{e}），仅保留分割结果": "Basic enhancement unavailable ({e}); kept the segmentation result only",
    "基础增强未通过保真校验，已回退为未增强版本": "Basic enhancement failed the fidelity check; reverted to the unenhanced version",
    "局部复原未通过保真校验（疑似改变颜色或纹样），已回退到基础增强版本":
        "Local restoration failed the fidelity check (it may have changed color or pattern); reverted to basic enhancement",
    "局部复原不可用（{e}），已回退到基础增强版本": "Local restoration unavailable ({e}); reverted to basic enhancement",
    "质量达标，无需增强": "Quality is good; no enhancement needed",
    "建议重拍，不执行增强": "Retake recommended; enhancement skipped",
    # 任务与处理说明
    "原图缺失": "Original image missing",
    "缺少分割蒙版，请先重新分割": "Segmentation mask missing; please segment again first",
    "无可用蒙版": "No mask available",
    "处理超时（超过 {n} 秒），已保留完成部分，可重新提交": "Processing timed out (over {n} s); finished steps were kept and you can resubmit",
    "{stage} 阶段失败：{e}": "{stage} step failed: {e}",
    "{stage}阶段失败（{e}），已跳过": "{stage} step failed ({e}) and was skipped",
    "部分阶段失败：{stages}": "Some steps failed: {stages}",
    "建议重拍：{reasons}。未执行生成式修复，可手动框选衣物后重新分割。":
        "Retake recommended: {reasons}. No generative repair was applied; you can draw a box around the garment and segment again.",
    "当前显示的是未经增强的分割结果。": "Showing the segmentation result without enhancement.",
    "局部复原未启用或未通过校验，当前为基础增强结果。": "Local restoration was off or failed verification; showing the basic enhancement result.",
    "分割由传统方法（颜色+边缘+GrabCut）生成。": "Segmented with the traditional method (color + edges + GrabCut).",
    "部分标签置信度较低，待确认。": "Some labels have low confidence and need confirming.",
    "AI 识别暂不可用（{e}），已改用本地算法": "AI recognition unavailable ({e}); used the local algorithm instead",
    # AI 识别错误
    "图片编码失败": "Failed to encode the image",
    "未安装 anthropic SDK": "The anthropic SDK is not installed",
    "未安装 openai SDK": "The openai SDK is not installed",
    "模型认为图中不是衣物": "The model thinks the image is not a garment",
    "Anthropic API 密钥无效或未配置": "Anthropic API key is invalid or missing",
    "Anthropic API 请求过于频繁": "Too many requests to the Anthropic API",
    "Anthropic API 返回错误 {code}": "Anthropic API returned error {code}",
    "无法连接 Anthropic API": "Couldn't connect to the Anthropic API",
    "模型拒绝了该请求": "The model declined the request",
    "模型未返回有效结果（{r}）": "The model returned no valid result ({r})",
    "未配置 DEEPSEEK_API_KEY": "DEEPSEEK_API_KEY is not set",
    "模型没有返回 JSON": "The model didn't return JSON",
    "模型返回的 JSON 不符合词表：{e}": "The model's JSON doesn't match the vocabulary: {e}",
    "DeepSeek API 密钥无效": "DeepSeek API key is invalid",
    "DeepSeek API 请求过于频繁或余额不足": "Too many requests to DeepSeek, or insufficient balance",
    "DeepSeek API 返回错误 {code}": "DeepSeek API returned error {code}",
    "无法连接 DeepSeek API": "Couldn't connect to the DeepSeek API",
    "DeepSeek 没有返回结果": "DeepSeek returned no result",
    "Value error, {e}": "{e}",
    # 搭配推荐理由
    "全身为中性色（{names}），稳妥耐看": "All neutral colors ({names}): a safe, timeless look",
    "以{color}为唯一亮色，其余为中性色，主次分明": "{color} is the only accent color against neutrals, giving a clear focus",
    "彩色较多（{names}），视觉略杂": "Many colors ({names}); it may look a little busy",
    "配色：{names}": "Colors: {names}",
    "{a}与{b}为邻近色，过渡自然": "{a} and {b} are analogous colors that blend naturally",
    "{a}与{b}为互补色，对比鲜明": "{a} and {b} are complementary colors with strong contrast",
    "{a}与{b}色相关系较弱，搭配风险较高": "{a} and {b} don't relate well in hue; a riskier pairing",
    "所有单品均适合{season}季": "Every item suits {season}",
    "{p}% 的单品与{season}季完全匹配，其余为相近季节": "{p}% of the items match {season} exactly; the rest suit a neighboring season",
    "包含 {n} 件尚未穿过的单品：{names}": "Includes {n} item(s) you haven't worn yet: {names}",
    "优先选择了近期较少穿着的单品，衣物使用更均衡": "Favors items you've worn less recently, for more balanced use",
    "{season}季加一件外套，兼顾保暖": "Adds outerwear to stay warm in {season}",
    # 穿搭照拆分
    "拆分结果不存在或已过期": "This result no longer exists or has expired",
    "拆分失败，请换一张照片重试": "Couldn't split this photo. Please try another one.",
    "选择的单品不存在": "A selected item doesn't exist",
    "服装解析模型不可用，衣服的边缘可能不够准确": "The clothing parsing model is unavailable, so garment edges may be less accurate",
    "未配置 AI 识别，只能拆出上装、下装和连衣裙；鞋、包和配饰需要 AI 识别":
        "AI recognition isn't configured, so only tops, bottoms and dresses can be split out; shoes, bags and accessories need AI recognition",
    "没有在照片里找到可拆分的单品": "No items were found in this photo",
    "未配置 AI 识别": "AI recognition isn't configured",
    "模型返回的 JSON 不符合要求：{e}": "The model's JSON didn't match the expected format: {e}",
    # AI 商品图生成
    "还有单品正在生成商品图，请稍候再确认": "Some product images are still being generated. Please wait a moment.",
    "生成商品图失败": "Couldn't generate the product image",
    "未配置商品图生成服务，单品图是从照片直接抠出的；配置后可生成完整的白底商品图":
        "No product image service is configured, so items are cut straight out of the photo; configure one to get complete product shots on white",
    "未配置商品图生成服务": "No product image service is configured",
    "生成商品图超时": "Generating the product image timed out",
    "无法连接商品图生成服务": "Can't reach the product image service",
    "无法连接商品图生成服务（{e}）": "Can't reach the product image service ({e})",
    "火山方舟 API 密钥无效，或未开通该图片生成模型": "The Volcengine Ark API key is invalid, or the image model isn't enabled",
    "火山方舟 API 返回错误 {code}": "Volcengine Ark API returned error {code}",
    "火山方舟没有返回图片": "Volcengine Ark returned no image",
    "阿里云百炼 API 密钥无效，或未开通该图像编辑模型": "The Alibaba Model Studio API key is invalid, or the image editing model isn't enabled",
    "阿里云百炼 API 返回错误 {code}": "Alibaba Model Studio API returned error {code}",
    "阿里云百炼没有返回图片": "Alibaba Model Studio returned no image",
    "魔搭 API 密钥无效，或账号未绑定阿里云、未开通 API-Inference（{e}）":
        "The ModelScope token is invalid, or the account isn't linked to Alibaba Cloud or enabled for API-Inference ({e})",
    "魔搭今日免费额度已用完或请求过于频繁": "ModelScope's free quota for today is used up, or requests are too frequent",
    "魔搭 API 返回错误 {code}": "ModelScope API returned error {code}",
    "魔搭没有返回任务编号": "ModelScope returned no task ID",
    "魔搭没有返回图片": "ModelScope returned no image",
    "魔搭生成失败 {e}": "ModelScope generation failed {e}",
    "下载生成图失败（{code}）": "Couldn't download the generated image ({code})",
    "生成结果不是有效的图片": "The generated result isn't a valid image",
}

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _compile(template: str) -> Pattern[str]:
    out, pos = [], 0
    for m in _PLACEHOLDER.finditer(template):
        out.append(re.escape(template[pos:m.start()]))
        out.append(f"(?P<{m.group(1)}>.+?)")
        pos = m.end()
    out.append(re.escape(template[pos:]))
    return re.compile("".join(out), re.S)


# 按模板固定文字的长度降序匹配，越具体的模板越先尝试
_TEMPLATES: List[Tuple[Pattern[str], str]] = sorted(
    ((_compile(k), v) for k, v in EN.items() if "{" in k),
    key=lambda t: -len(_PLACEHOLDER.sub("", t[0].pattern)),
)


def _fragment(text: str, depth: int) -> str:
    """翻译占位符匹配到的片段：可能是颜色名列表、嵌套的错误原因等。"""
    if "、" in text:
        return ", ".join(_fragment(p, depth) for p in text.split("、"))
    if "；" in text:
        return "; ".join(_fragment(p, depth) for p in text.split("；"))
    return translate(text, depth + 1)


def translate(text: str, depth: int = 0) -> str:
    """把一条中文提示翻译成英文；不认识的文字原样返回。"""
    s = text.strip()
    if not s or depth > 4:
        return text
    if s in EN:
        return EN[s]
    if s in VOCAB_EN:
        return VOCAB_EN[s]
    for pattern, en in _TEMPLATES:
        m = pattern.fullmatch(s)
        if m:
            return en.format(**{k: _fragment(v, depth) for k, v in m.groupdict().items()})
    return text


def localize_text(text: str) -> str:
    return "\n".join(translate(line) for line in text.split("\n"))


def localize(obj: Any, key: str | None = None) -> Any:
    """递归处理 JSON：只翻译 LOCALIZED_KEYS 下的字符串。"""
    if isinstance(obj, dict):
        return {k: localize(v, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [localize(v, key) for v in obj]
    if isinstance(obj, str) and key in LOCALIZED_KEYS:
        return localize_text(obj)
    return obj


def t(text: str) -> str:
    """请求处理中直接取当前语言的文字。"""
    return localize_text(text) if current_lang.get() == "en" else text


class LocalizeMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        lang = parse_accept_language(request.headers.get("accept-language"))
        token = current_lang.set(lang)
        try:
            response = await call_next(request)
        finally:
            current_lang.reset(token)
        if lang != "en" or not response.headers.get("content-type", "").startswith("application/json"):
            return response
        body = b"".join([chunk async for chunk in response.body_iterator])
        try:
            data = localize(json.loads(body))
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        except ValueError:
            pass
        headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
        return Response(body, status_code=response.status_code, headers=headers, media_type="application/json")
