"""集中配置（NFR-06）：模型版本、阈值、档位等均以环境变量 / .env 管理。

所有变量以 ``WARDROBE_`` 为前缀，例如 ``WARDROBE_ENHANCE_TIER=full``。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List, Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WARDROBE_", env_file=str(BACKEND_DIR / ".env"), extra="ignore")

    # --- 服务 ---
    app_name: str = "Digital Wardrobe API"
    database_url: str = f"sqlite:///{BACKEND_DIR / 'data' / 'wardrobe.db'}"
    storage_dir: Path = BACKEND_DIR / "data" / "storage"
    cors_origins: List[str] = ["*"]
    log_level: str = "INFO"

    # --- 鉴权（FR-01 / NFR-03）---
    secret_key: str = "change-me-in-production-please-use-a-long-random-string"
    access_token_minutes: int = 30
    refresh_token_days: int = 14
    min_password_length: int = 8

    # --- 上传校验（FR-02）---
    max_upload_mb: float = 15.0
    max_batch_files: int = 20
    min_image_side: int = 128
    max_image_side: int = 2048  # 规范化后的最长边
    allowed_formats: List[str] = ["JPEG", "PNG", "WEBP", "MPO"]

    # --- 流水线 ---
    job_timeout_seconds: float = 120.0  # 单张图片统一超时阈值（6.4）
    segmenter: Literal["auto", "sam", "rembg", "grabcut"] = "auto"
    sam_checkpoint: str = ""  # segment-anything 权重路径
    sam_model_type: str = "vit_b"
    enhance_tier: Literal["basic", "full"] = "basic"  # 6.2 两个档位
    realesrgan_weights: str = ""  # 可选：Real-ESRGAN 权重
    inpaint_backend: Literal["opencv", "diffusion"] = "opencv"
    diffusion_model: str = "runwayml/stable-diffusion-inpainting"
    diffusion_seed: int = 1234
    recognizer_weights: str = ""  # 可选：ResNet50 微调权重（scripts/train_classifier.py 产出）
    # 属性识别后端：auto = 设置了 ANTHROPIC_API_KEY 就用 Claude，否则用本地算法
    # auto：有 ANTHROPIC_API_KEY 用 Claude，否则有 DEEPSEEK_API_KEY 用 DeepSeek，否则本地算法
    recognizer: Literal["auto", "claude", "deepseek", "local"] = "auto"
    claude_model: str = "claude-opus-5-5"
    claude_effort: Literal["low", "medium", "high"] = "low"
    claude_timeout_seconds: float = 30.0
    # 也可写在 .env 中（pydantic-settings 不会把 .env 导出到进程环境，因此单独读取）
    # DeepSeek（OpenAI 兼容接口；也可改地址接入其他兼容服务，如通义千问 VL）
    deepseek_api_key: str = Field(
        default="", repr=False, validation_alias=AliasChoices("DEEPSEEK_API_KEY", "WARDROBE_DEEPSEEK_API_KEY")
    )
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"  # 需为支持图片输入的模型
    detect_coords: Literal["pixel", "norm1000"] = "pixel"  # 穿搭照拆分时让模型返回的坐标形式
    anthropic_api_key: str = Field(
        default="", repr=False, validation_alias=AliasChoices("ANTHROPIC_API_KEY", "WARDROBE_ANTHROPIC_API_KEY")
    )

    # --- 商品图生成（穿搭照拆分后，把每件单品重新生成为白底商品图）---
    # auto：配置了的服务按 魔搭（免费）→ 火山方舟 → 阿里云百炼 的顺序尝试，前一个失败才用下一个；
    # 填 ark / dashscope / modelscope 则只用这一个；off：不生成
    imagegen: Literal["auto", "ark", "dashscope", "modelscope", "off"] = "auto"
    ark_api_key: str = Field(default="", repr=False, validation_alias=AliasChoices("ARK_API_KEY", "WARDROBE_ARK_API_KEY"))
    ark_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    ark_image_model: str = "doubao-seedream-5-5-261028"  # 也可填推理接入点 ID（ep-...）
    ark_image_size: str = "1K"
    dashscope_api_key: str = Field(
        default="", repr=False, validation_alias=AliasChoices("DASHSCOPE_API_KEY", "WARDROBE_DASHSCOPE_API_KEY")
    )
    dashscope_base_url: str = "https://dashscope.aliyuncs.com/api/v1"  # 新加坡地域：https://dashscope-intl.aliyuncs.com/api/v1
    dashscope_image_model: str = "qwen-image-edit-plus"
    # 魔搭 ModelScope API-Inference（开源 Qwen-Image-Edit-2511，异步任务）
    modelscope_api_key: str = Field(
        default="", repr=False, validation_alias=AliasChoices("MODELSCOPE_API_KEY", "WARDROBE_MODELSCOPE_API_KEY")
    )
    modelscope_base_url: str = "https://api-inference.modelscope.cn/v1"
    modelscope_image_model: str = "Qwen/Qwen-Image-Edit-2511"  # 比 2509 更忠于原图；也可改回 Qwen/Qwen-Image-Edit-2509
    modelscope_wait_seconds: float = 600.0  # 单件排队 + 生成的总等待时间
    # 免费服务同时提交多个任务时排队很久、容易超时，默认一次只提交一件，其余在本机排队
    modelscope_concurrency: int = 1
    modelscope_fallback_wait_seconds: float = 180.0  # 配了付费服务兜底时，魔搭最多等这么久就转用付费服务
    imagegen_timeout_seconds: float = 120.0
    imagegen_workers: int = 4

    # --- 质量判定阈值（5.2）---
    sharpness_good: float = 10.0  # 平滑后拉普拉斯方差（512 长边下）
    sharpness_min: float = 4.5
    brightness_low: float = 95.0
    brightness_high: float = 232.0
    overexposed_ratio_max: float = 0.35
    completeness_min_area: float = 0.008  # 项链、手表等细小配饰面积占比很低
    completeness_max_border_touch: float = 0.25
    quality_pass_score: float = 0.70
    quality_recapture_score: float = 0.35

    # --- 保真校验（5.4）---
    fidelity_max_color_shift: float = 2.0  # 蒙版内平均 rg 色度偏移上限（百分点）
    fidelity_min_structure: float = 0.80  # 边缘结构相关性下限

    # --- 识别（5.5）---
    confidence_threshold: float = 0.60

    # --- 闲置提醒（FR-13）---
    idle_days: int = 60

    @property
    def storage_path(self) -> Path:
        p = Path(self.storage_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()
