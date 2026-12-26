from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from .vocab import CATEGORIES, PALETTE, SEASONS


# ---------------------------------------------------------------- 鉴权
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    created_at: datetime


# ---------------------------------------------------------------- 衣物
class ClothesOut(BaseModel):
    id: int
    name: str
    category: Optional[str]
    color: Optional[str]
    color_hex: Optional[str]
    season: Optional[str]
    brand: Optional[str]
    note: Optional[str]
    favorite: bool
    quality_status: str
    processing_status: str
    segmentation_method: Optional[str]
    enhancement_mode: Optional[str]
    processing_notice: Optional[str]
    recognition_confidence: Optional[Dict[str, float]]
    pending_fields: List[str]
    images: Dict[str, str]  # kind -> 需鉴权的接口路径
    image_origin: Optional[str] = None  # 非空表示 original 为 AI 生成的商品图，source 为照片中的真实局部
    wear_count: int = 0
    last_worn: Optional[datetime] = None
    latest_job_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime


class ClothesDetailOut(ClothesOut):
    quality_metrics: Optional[dict] = None


class ClothesPage(BaseModel):
    items: List[ClothesOut]
    total: int
    page: int
    page_size: int


class ClothesPatch(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    category: Optional[str] = None
    color: Optional[str] = None
    season: Optional[str] = None
    brand: Optional[str] = Field(None, max_length=80)
    note: Optional[str] = Field(None, max_length=2000)
    favorite: Optional[bool] = None
    confirm: Optional[List[Literal["category", "color", "season"]]] = None  # 确认识别结果而不修改

    @field_validator("category")
    @classmethod
    def _cat(cls, v):
        if v is not None and v not in CATEGORIES:
            raise ValueError(f"未知类别，可选：{', '.join(CATEGORIES)}")
        return v

    @field_validator("color")
    @classmethod
    def _color(cls, v):
        if v is not None and v not in PALETTE:
            raise ValueError(f"未知颜色，可选：{', '.join(PALETTE)}")
        return v

    @field_validator("season")
    @classmethod
    def _season(cls, v):
        if v is not None and v not in SEASONS:
            raise ValueError(f"未知季节，可选：{', '.join(SEASONS)}")
        return v


class ReprocessIn(BaseModel):
    stages: List[Literal["segmentation", "enhancement"]] = ["segmentation"]
    box: Optional[List[int]] = Field(None, min_length=4, max_length=4, description="手动框选 [x0,y0,x1,y1]，原图坐标")
    point: Optional[List[int]] = Field(None, min_length=2, max_length=2, description="点击提示 [x,y]")
    tier: Optional[Literal["basic", "full"]] = None


class UploadAccepted(BaseModel):
    clothes_id: int
    job_id: int
    filename: Optional[str] = None


class UploadRejected(BaseModel):
    filename: Optional[str]
    error: str


class UploadOut(BaseModel):
    accepted: List[UploadAccepted]
    rejected: List[UploadRejected]


# ---------------------------------------------------------------- 任务
class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    clothes_id: int
    kind: str
    stage: str
    status: str
    model_version: Optional[dict]
    params: Optional[dict]
    stage_results: Optional[dict]
    error: Optional[str]
    created_at: datetime
    started_at: Optional[datetime]
    finished_at: Optional[datetime]


# ---------------------------------------------------------------- 穿搭
class OutfitIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: Optional[str] = Field(None, max_length=2000)
    clothes_ids: List[int] = Field(min_length=1, max_length=12)
    season: Optional[str] = None
    occasion: Optional[str] = Field(None, max_length=64)
    source: Literal["manual", "recommended"] = "manual"
    canvas: Optional[Dict[str, Any]] = None  # 搭配画布布局，客户端自定义结构


class OutfitPatch(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    description: Optional[str] = Field(None, max_length=2000)
    clothes_ids: Optional[List[int]] = Field(None, min_length=1, max_length=12)
    season: Optional[str] = None
    occasion: Optional[str] = Field(None, max_length=64)
    canvas: Optional[Dict[str, Any]] = None


class OutfitOut(BaseModel):
    id: int
    name: str
    description: Optional[str]
    season: Optional[str]
    occasion: Optional[str]
    source: str
    created_at: datetime
    items: List[ClothesOut]
    canvas: Optional[Dict[str, Any]] = None
    cover: Optional[str] = None  # 画布封面图的鉴权接口路径


class RecommendIn(BaseModel):
    season: Optional[str] = None  # 不填则按当前月份推断
    occasion: Optional[str] = None
    anchor_clothes_id: Optional[int] = None  # 指定必须包含的单品
    count: int = Field(3, ge=1, le=10)


class RecommendationOut(BaseModel):
    items: List[ClothesOut]
    score: float
    reasons: List[str]
    season: str


# ---------------------------------------------------------------- 使用记录
class UsageIn(BaseModel):
    clothes_ids: List[int] = Field(default_factory=list, max_length=20)
    outfit_id: Optional[int] = None
    used_at: Optional[datetime] = None
    occasion: Optional[str] = Field(None, max_length=64)


class UsageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    clothes_id: int
    used_at: datetime
    occasion: Optional[str]


class DeleteAccountIn(BaseModel):
    password: str
