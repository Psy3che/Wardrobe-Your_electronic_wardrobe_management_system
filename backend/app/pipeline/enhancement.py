"""图像增强与修复（FR-05，5.4 节）与保真校验。

两个档位（6.2）：
* basic —— 通用质量提升：去噪、光照均衡、锐化、必要时超分，统一为正方形画布；
* full  —— 在 basic 基础上，仅在衣物蒙版内做局部复原：
  抑制反光高光（修补）并减弱褶皱造成的中尺度明暗起伏。
  默认使用可在 CPU 上运行的 OpenCV 实现；配置 ``inpaint_backend=diffusion``
  且安装 diffusers 时，改用扩散模型局部重绘（固定提示词模板与随机种子，可复现）。

保真约束：结果与原图在蒙版内比较色偏（a*b* 色度差）与结构（边缘相关性），
超过阈值即作废并回退到上一档（full -> basic -> 不增强）。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from ..config import get_settings
from .imaging import mask_bbox

log = logging.getLogger(__name__)

OUTPUT_SIZE = 1024
PROMPT_TEMPLATE = (
    "the same garment, flat lay product photo, smooth fabric without wrinkles, "
    "identical color, identical pattern, identical design"
)
NEGATIVE_PROMPT = "new logo, new pocket, new decoration, different color, different pattern, text, watermark"


@dataclass
class EnhancementResult:
    bgr: np.ndarray  # 正方形画布上的增强图（BGR）
    alpha: np.ndarray  # 对应蒙版
    mode: str  # basic / full / basic_fallback / none
    params: Dict = field(default_factory=dict)
    fidelity: Dict = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)


# ---------------------------------------------------------------- 画布规范化
def to_square_canvas(bgr: np.ndarray, mask: np.ndarray, size: int = OUTPUT_SIZE) -> Tuple[np.ndarray, np.ndarray]:
    """按蒙版外接框裁剪并居中放入统一尺寸的正方形画布（统一分辨率与长宽比）。"""
    x0, y0, x1, y1 = mask_bbox(mask, pad_ratio=0.06)
    crop, mcrop = bgr[y0:y1, x0:x1], mask[y0:y1, x0:x1]
    h, w = crop.shape[:2]
    inner = int(size * 0.92)
    scale = inner / max(h, w)
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LANCZOS4
    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    crop = cv2.resize(crop, (nw, nh), interpolation=interp)
    mcrop = cv2.resize(mcrop, (nw, nh), interpolation=cv2.INTER_LINEAR)
    canvas = np.full((size, size, 3), 255, np.uint8)
    alpha = np.zeros((size, size), np.uint8)
    ox, oy = (size - nw) // 2, (size - nh) // 2
    canvas[oy:oy + nh, ox:ox + nw] = crop
    alpha[oy:oy + nh, ox:ox + nw] = mcrop
    return canvas, alpha


# ---------------------------------------------------------------- basic 档
def _srgb_to_linear(bgr: np.ndarray) -> np.ndarray:
    x = bgr.astype(np.float32) / 255.0
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def _linear_to_srgb(lin: np.ndarray) -> np.ndarray:
    x = np.clip(lin, 0, 1)
    y = np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)
    return np.clip(y * 255.0 + 0.5, 0, 255).astype(np.uint8)


def _chromaticity(bgr: np.ndarray) -> np.ndarray:
    """线性 RGB 的 rg 色度坐标（与曝光强弱无关，只反映"是什么颜色"）。"""
    lin = _srgb_to_linear(bgr)
    s = lin.sum(axis=-1, keepdims=True) + 1e-4
    return (lin / s)[..., [2, 1]]  # r, g


def _estimate_noise(gray: np.ndarray) -> float:
    lap = cv2.Laplacian(gray.astype(np.float32), cv2.CV_32F)
    # 3x3 拉普拉斯算子对白噪声的放大倍数约为 sqrt(20)
    return float(np.median(np.abs(lap)) * 1.4826 / 4.47)


def _super_resolve(bgr: np.ndarray, factor: int) -> Tuple[np.ndarray, str]:
    s = get_settings()
    if s.realesrgan_weights:
        try:  # 可选：Real-ESRGAN
            from basicsr.archs.rrdbnet_arch import RRDBNet
            from realesrgan import RealESRGANer

            model = RRDBNet(num_in_ch=3, num_out_ch=3, num_feat=64, num_block=23, num_grow_ch=32, scale=4)
            up = RealESRGANer(scale=4, model_path=s.realesrgan_weights, model=model, half=False)
            out, _ = up.enhance(bgr, outscale=factor)
            return out, "realesrgan"
        except Exception as e:  # noqa: BLE001
            log.warning("Real-ESRGAN 不可用，退回 Lanczos 插值：%s", e)
    h, w = bgr.shape[:2]
    return cv2.resize(bgr, (w * factor, h * factor), interpolation=cv2.INTER_LANCZOS4), "lanczos"


def basic_enhance(bgr: np.ndarray, mask: np.ndarray) -> Tuple[np.ndarray, Dict]:
    """返回增强后的原分辨率 BGR 图（之后统一裁剪到画布）。"""
    params: Dict = {}
    x0, y0, x1, y1 = mask_bbox(mask)
    garment_long = max(x1 - x0, y1 - y0)
    img = bgr.copy()
    m = mask > 127

    # 1) 去噪（先于超分，避免噪声被放大）：强度由噪声估计自适应
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    sigma = _estimate_noise(gray)
    h = float(np.clip(sigma * 2.2, 3, 18))
    if sigma > 2.0:  # 明显噪声时先做 3x3 中值滤波去除脉冲/截断噪点
        img = cv2.medianBlur(img, 3)
    img = cv2.fastNlMeansDenoisingColored(img, None, h, h, 7, 21)
    params["denoise"] = {"noise_sigma": round(sigma, 2), "h": round(h, 2)}

    # 2) 光照均衡：在线性 RGB 中做曝光增益（保持色度比例，即色相与饱和度不变），
    #    再对亮度通道做轻度 CLAHE 局部对比度均衡
    #    曝光按整幅画面估计（背景通常较亮），以免把本身深色的衣物误当作欠曝
    lin = _srgb_to_linear(img)
    lum = (0.2126 * lin[:, :, 2] + 0.7152 * lin[:, :, 1] + 0.0722 * lin[:, :, 0])
    med = float(np.median(lum))
    if med < 0.15:
        gain = float(np.clip(0.45 / max(med, 1e-4), 1.0, 6.0))
    elif med > 0.85:
        gain = 0.75 / med
    else:
        gain = 1.0
    img = _linear_to_srgb(lin * gain)
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    clahe = cv2.createCLAHE(clipLimit=1.2, tileGridSize=(8, 8))
    lab[:, :, 0] = clahe.apply(lab[:, :, 0])
    img = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    params["illumination"] = {"scene_median_luminance": round(med, 4), "exposure_gain": round(gain, 3), "clahe_clip": 1.2}

    # 3) 超分：衣物主体有效分辨率过低时放大
    if garment_long < 640:
        factor = 2 if garment_long >= 320 else 3
        img, sr = _super_resolve(img, factor)
        mask = cv2.resize(mask, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)
        m = mask > 127
        params["super_resolution"] = {"factor": factor, "method": sr}

    # 4) 锐化：带阈值的非锐化掩模
    # 只增强高于阈值的细节，避免把残余噪声一起锐化
    blur = cv2.GaussianBlur(img, (0, 0), 1.5)
    detail = img.astype(np.int16) - blur.astype(np.int16)
    detail[np.abs(detail) < 4] = 0
    img = np.clip(img.astype(np.int16) + (0.6 * detail).astype(np.int16), 0, 255).astype(np.uint8)
    params["sharpen"] = {"amount": 0.6, "sigma": 1.5, "threshold": 4}
    return img, {"params": params, "mask": mask}


# ---------------------------------------------------------------- full 档：蒙版内局部复原
def _masked_blur(channel: np.ndarray, mask: np.ndarray, sigma: float) -> np.ndarray:
    """归一化卷积：只用蒙版内像素做平滑，避免背景渗入。"""
    mf = (mask > 127).astype(np.float32)
    num = cv2.GaussianBlur(channel.astype(np.float32) * mf, (0, 0), sigma)
    den = cv2.GaussianBlur(mf, (0, 0), sigma)
    return num / np.maximum(den, 1e-3)


def opencv_local_restore(bgr: np.ndarray, mask: np.ndarray) -> Tuple[np.ndarray, Dict]:
    m = mask > 127
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    L = lab[:, :, 0].astype(np.float32)
    a, b = lab[:, :, 1].astype(np.float32), lab[:, :, 2].astype(np.float32)
    chroma = np.sqrt((a - 128) ** 2 + (b - 128) ** 2)

    # 反光高光：蒙版内过亮且低饱和的小区域 -> 修补
    garment_l = L[m]
    hi_thr = max(235.0, float(np.percentile(garment_l, 99.5))) if garment_l.size else 250.0
    spec = (m & (L >= hi_thr) & (chroma < 12)).astype(np.uint8) * 255
    spec = cv2.morphologyEx(spec, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    spec_ratio = float((spec > 0).sum() / max(1, m.sum()))
    out = bgr
    if 0 < spec_ratio < 0.05:  # 太大的过曝区域无法可靠修补，交给质量判定
        out = cv2.inpaint(bgr, cv2.dilate(spec, np.ones((5, 5), np.uint8)), 5, cv2.INPAINT_TELEA)
        lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
        L = lab[:, :, 0].astype(np.float32)

    # 褶皱：中尺度明暗起伏 = 保边平滑(L) - 大尺度光照(L)；在强边缘（纹样/结构线）处保护
    long_side = max(bgr.shape[:2])
    base = cv2.bilateralFilter(L, 9, 25, 9)
    illum = _masked_blur(L, mask, sigma=long_side / 18)
    crease = base - illum
    gx = cv2.Sobel(L, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(L, cv2.CV_32F, 0, 1, ksize=3)
    edge = np.sqrt(gx ** 2 + gy ** 2)
    protect = np.clip(edge / 60.0, 0, 1)  # 纹样边缘处不压平
    strength = 0.45
    L_new = L - strength * crease * (1 - protect)
    L_new = np.where(m, L_new, L)
    lab[:, :, 0] = np.clip(L_new, 0, 255).astype(np.uint8)
    out = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    return out, {
        "backend": "opencv",
        "specular_ratio": round(spec_ratio, 4),
        "crease_strength": strength,
        "illumination_sigma": round(long_side / 18, 1),
    }


_diffusion_pipe = None


def diffusion_local_restore(bgr: np.ndarray, mask: np.ndarray) -> Tuple[np.ndarray, Dict]:
    """扩散模型蒙版内局部重绘（需 GPU 与 diffusers）。提示词与种子固定以便复现。"""
    global _diffusion_pipe
    import torch
    from diffusers import StableDiffusionInpaintPipeline
    from PIL import Image

    s = get_settings()
    if _diffusion_pipe is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"
        _diffusion_pipe = StableDiffusionInpaintPipeline.from_pretrained(s.diffusion_model).to(device)
    h, w = bgr.shape[:2]
    img = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)).resize((512, 512))
    # 只重绘蒙版内部（腐蚀后），轮廓保持原样
    inner = cv2.erode(mask, np.ones((15, 15), np.uint8))
    mimg = Image.fromarray(inner).resize((512, 512))
    gen = torch.Generator(device=_diffusion_pipe.device).manual_seed(s.diffusion_seed)
    params = {"strength": 0.35, "guidance_scale": 6.0, "num_inference_steps": 30}
    out = _diffusion_pipe(
        prompt=PROMPT_TEMPLATE, negative_prompt=NEGATIVE_PROMPT, image=img, mask_image=mimg,
        generator=gen, **params,
    ).images[0]
    out = cv2.cvtColor(np.asarray(out.resize((w, h), Image.LANCZOS)), cv2.COLOR_RGB2BGR)
    alpha = (inner.astype(np.float32) / 255.0)[..., None]
    blended = (out * alpha + bgr * (1 - alpha)).astype(np.uint8)
    return blended, {
        "backend": "diffusion", "model": s.diffusion_model, "seed": s.diffusion_seed,
        "prompt": PROMPT_TEMPLATE, "negative_prompt": NEGATIVE_PROMPT, **params,
    }


# ---------------------------------------------------------------- 保真校验
def fidelity_check(reference: np.ndarray, candidate: np.ndarray, alpha: np.ndarray) -> Dict:
    """reference/candidate 为同尺寸画布。比较蒙版内色度偏移与边缘结构相关性。"""
    s = get_settings()
    m = cv2.erode((alpha > 127).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    if m.sum() < 50:
        return {"passed": False, "reason": "蒙版过小，无法校验"}
    # 主色偏移：蒙版内平均 rg 色度之差（×100，单位为百分点）。色度与曝光无关，
    # 因此提亮、去噪不会被误判，而改色/偏色会被捕捉。
    ref_c, can_c = _chromaticity(reference)[m], _chromaticity(candidate)[m]
    mean_shift = float(np.linalg.norm(can_c.mean(axis=0) - ref_c.mean(axis=0)) * 100)
    # 局部色偏：缩小到 128px（区域平均抑制噪声）后，逐块色度差的 90 分位，
    # 用于捕捉局部纹样颜色被篡改；只统计不过暗的区域，暗部色度不稳定
    def small(x):
        return cv2.resize(x, (128, 128), interpolation=cv2.INTER_AREA)

    ms = cv2.resize(m.astype(np.uint8), (128, 128), interpolation=cv2.INTER_NEAREST) > 0
    rs, cs = small(reference), small(candidate)
    bright = ms & (_srgb_to_linear(rs).mean(axis=-1) > 0.02)
    if bright.sum() >= 10:
        local = np.linalg.norm(_chromaticity(cs)[bright] - _chromaticity(rs)[bright], axis=1) * 100
    else:
        local = np.zeros(1)
    p90 = float(np.percentile(local, 90))

    def edges(x: np.ndarray) -> np.ndarray:
        g = cv2.cvtColor(cv2.resize(x, (256, 256), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        # 先做中等强度平滑：比较的是款式/纹样结构，而不是噪声这样的细碎边缘
        g = cv2.GaussianBlur(g, (0, 0), 1.6).astype(np.float32)
        return np.sqrt(cv2.Sobel(g, cv2.CV_32F, 1, 0) ** 2 + cv2.Sobel(g, cv2.CV_32F, 0, 1) ** 2)

    m_small = cv2.resize(m.astype(np.uint8), (256, 256), interpolation=cv2.INTER_NEAREST) > 0
    e1, e2 = edges(reference)[m_small], edges(candidate)[m_small]
    if e1.std() < 1e-3 or e2.std() < 1e-3:
        structure = 1.0 if abs(e1.mean() - e2.mean()) < 1 else 0.0
    else:
        structure = float(np.corrcoef(e1, e2)[0, 1])
    passed = mean_shift <= s.fidelity_max_color_shift and p90 <= s.fidelity_max_color_shift * 3 and structure >= s.fidelity_min_structure
    return {
        "passed": bool(passed),
        "color_shift": round(mean_shift, 3),
        "local_color_shift_p90": round(p90, 3),
        "structure_corr": round(structure, 4),
        "thresholds": {"color_shift": s.fidelity_max_color_shift, "structure": s.fidelity_min_structure},
    }


# ---------------------------------------------------------------- 入口
def enhance(bgr: np.ndarray, mask: np.ndarray, tier: Optional[str] = None) -> EnhancementResult:
    s = get_settings()
    tier = tier or s.enhance_tier
    notes: List[str] = []
    ref_canvas, ref_alpha = to_square_canvas(bgr, mask)

    try:
        basic_img, info = basic_enhance(bgr, mask)
        basic_mask = info["mask"]
        basic_canvas, basic_alpha = to_square_canvas(basic_img, basic_mask)
        basic_fid = fidelity_check(ref_canvas, basic_canvas, ref_alpha)
    except Exception as e:  # noqa: BLE001
        log.exception("基础增强失败")
        notes.append(f"基础增强不可用（{e}），仅保留分割结果")
        return EnhancementResult(ref_canvas, ref_alpha, "none", {}, {}, notes)

    if not basic_fid["passed"]:
        notes.append("基础增强未通过保真校验，已回退为未增强版本")
        return EnhancementResult(ref_canvas, ref_alpha, "none", info["params"], {"basic": basic_fid}, notes)

    params = {"basic": info["params"]}
    fid = {"basic": basic_fid}
    if tier != "full":
        return EnhancementResult(basic_canvas, basic_alpha, "basic", params, fid, notes)

    try:
        if s.inpaint_backend == "diffusion":
            full_img, full_params = diffusion_local_restore(basic_img, basic_mask)
        else:
            full_img, full_params = opencv_local_restore(basic_img, basic_mask)
        full_canvas, _ = to_square_canvas(full_img, basic_mask)
        full_fid = fidelity_check(ref_canvas, full_canvas, ref_alpha)
        params["full"] = full_params
        fid["full"] = full_fid
        if full_fid["passed"]:
            return EnhancementResult(full_canvas, basic_alpha, "full", params, fid, notes)
        notes.append("局部复原未通过保真校验（疑似改变颜色或纹样），已回退到基础增强版本")
    except Exception as e:  # noqa: BLE001
        log.warning("局部复原不可用：%s", e)
        notes.append(f"局部复原不可用（{e}），已回退到基础增强版本")
    return EnhancementResult(basic_canvas, basic_alpha, "basic_fallback", params, fid, notes)
