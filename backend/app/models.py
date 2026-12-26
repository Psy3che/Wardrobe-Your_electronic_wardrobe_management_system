"""数据模型（第 8 章 表9）。

在规格给出的关键字段之外，补充了少量实现所需字段（缩略图、置信度明细、
处理方式说明等），均在注释中注明用途。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # 刷新令牌版本号：注销/修改密码时自增，使旧刷新令牌全部失效
    token_version: Mapped[int] = mapped_column(Integer, default=0)

    clothes: Mapped[List["Clothes"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    outfits: Mapped[List["Outfit"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class Clothes(Base):
    __tablename__ = "clothes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120), default="")

    # 三份图像 + 蒙版（存储目录内的相对路径，不对外暴露）
    original_image: Mapped[Optional[str]] = mapped_column(String(255))
    cutout_image: Mapped[Optional[str]] = mapped_column(String(255))
    enhanced_image: Mapped[Optional[str]] = mapped_column(String(255))
    mask_path: Mapped[Optional[str]] = mapped_column(String(255))
    thumb_path: Mapped[Optional[str]] = mapped_column(String(255))  # 网格缩略图（懒加载）
    # 从穿搭照拆分并由 AI 重新生成商品图时：source_image 是照片里截下的真实局部，
    # original_image 是生成的商品图；image_origin 记录生成方式（如 ai:ark:doubao-seedream-5-5）
    source_image: Mapped[Optional[str]] = mapped_column(String(255))
    image_origin: Mapped[Optional[str]] = mapped_column(String(80))

    # 识别结果
    category: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    color: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    color_hex: Mapped[Optional[str]] = mapped_column(String(7))
    season: Mapped[Optional[str]] = mapped_column(String(16), index=True)
    recognition_confidence: Mapped[Optional[dict]] = mapped_column(JSON)  # {category: .., color: .., season: ..}
    pending_fields: Mapped[Optional[list]] = mapped_column(JSON)  # 低置信度、待确认的字段
    user_confirmed: Mapped[Optional[list]] = mapped_column(JSON)  # 用户已确认/手工填写的字段，重处理不覆盖

    # 质量与处理
    quality_status: Mapped[str] = mapped_column(String(16), default="pending")  # pending/pass/enhance/recapture
    quality_metrics: Mapped[Optional[dict]] = mapped_column(JSON)
    processing_status: Mapped[str] = mapped_column(String(16), default="queued")  # queued/processing/done/failed
    segmentation_method: Mapped[Optional[str]] = mapped_column(String(32))
    enhancement_mode: Mapped[Optional[str]] = mapped_column(String(32))  # none/basic/full/basic_fallback
    processing_notice: Mapped[Optional[str]] = mapped_column(Text)  # 给用户看的降级/提示说明（6.4）

    brand: Mapped[Optional[str]] = mapped_column(String(80))
    note: Mapped[Optional[str]] = mapped_column(Text)
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship(back_populates="clothes")
    jobs: Mapped[List["ProcessingJob"]] = relationship(
        back_populates="clothes", cascade="all, delete-orphan", passive_deletes=True
    )
    usage_logs: Mapped[List["UsageLog"]] = relationship(
        back_populates="clothes", cascade="all, delete-orphan", passive_deletes=True
    )


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    clothes_id: Mapped[int] = mapped_column(ForeignKey("clothes.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24), default="full")  # full / reprocess
    stage: Mapped[str] = mapped_column(String(24), default="validate")  # 当前/最后所处阶段
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued/running/succeeded/failed
    model_version: Mapped[Optional[dict]] = mapped_column(JSON)  # 每个阶段所用方法与版本（6.3 可追溯）
    params: Mapped[Optional[dict]] = mapped_column(JSON)
    stage_results: Mapped[Optional[dict]] = mapped_column(JSON)  # {stage: {status, duration_ms, detail}}
    error: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime)

    clothes: Mapped[Clothes] = relationship(back_populates="jobs")


class Outfit(Base):
    __tablename__ = "outfits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[Optional[str]] = mapped_column(Text)
    season: Mapped[Optional[str]] = mapped_column(String(16))
    occasion: Mapped[Optional[str]] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(16), default="manual")  # manual / recommended
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # 搭配画布：单品位置、缩放、旋转、贴纸、背景（JSON）与渲染出的封面图（相对路径）
    canvas: Mapped[Optional[dict]] = mapped_column(JSON)
    cover_image: Mapped[Optional[str]] = mapped_column(String(255))

    user: Mapped[User] = relationship(back_populates="outfits")
    items: Mapped[List["OutfitItem"]] = relationship(
        back_populates="outfit", cascade="all, delete-orphan", passive_deletes=True
    )


class OutfitItem(Base):
    __tablename__ = "outfit_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    outfit_id: Mapped[int] = mapped_column(ForeignKey("outfits.id", ondelete="CASCADE"), index=True)
    clothes_id: Mapped[int] = mapped_column(ForeignKey("clothes.id", ondelete="CASCADE"), index=True)

    outfit: Mapped[Outfit] = relationship(back_populates="items")
    clothes: Mapped[Clothes] = relationship()


class UsageLog(Base):
    __tablename__ = "usage_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    clothes_id: Mapped[int] = mapped_column(ForeignKey("clothes.id", ondelete="CASCADE"), index=True)
    used_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    occasion: Mapped[Optional[str]] = mapped_column(String(64))

    clothes: Mapped[Clothes] = relationship(back_populates="usage_logs")


class LabelCorrection(Base):
    """FR-07：人工校正记录，作为后续模型迭代的数据来源。"""

    __tablename__ = "label_corrections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    clothes_id: Mapped[int] = mapped_column(ForeignKey("clothes.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(24))
    predicted_value: Mapped[Optional[str]] = mapped_column(String(64))
    predicted_confidence: Mapped[Optional[float]] = mapped_column(Float)
    corrected_value: Mapped[Optional[str]] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
