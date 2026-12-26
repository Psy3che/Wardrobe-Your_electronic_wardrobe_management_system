from __future__ import annotations

from datetime import datetime
from typing import Dict, Iterable, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Clothes, ProcessingJob, UsageLog
from ..schemas import ClothesDetailOut, ClothesOut


def usage_summary(db: Session, ids: Iterable[int]) -> Dict[int, Tuple[int, Optional[datetime]]]:
    ids = list(ids)
    if not ids:
        return {}
    rows = db.execute(
        select(UsageLog.clothes_id, func.count(UsageLog.id), func.max(UsageLog.used_at))
        .where(UsageLog.clothes_id.in_(ids))
        .group_by(UsageLog.clothes_id)
    ).all()
    return {cid: (cnt, last) for cid, cnt, last in rows}


def latest_jobs(db: Session, ids: Iterable[int]) -> Dict[int, int]:
    ids = list(ids)
    if not ids:
        return {}
    rows = db.execute(
        select(ProcessingJob.clothes_id, func.max(ProcessingJob.id))
        .where(ProcessingJob.clothes_id.in_(ids))
        .group_by(ProcessingJob.clothes_id)
    ).all()
    return dict(rows)


def image_links(item: Clothes) -> Dict[str, str]:
    """只返回需要鉴权的接口路径，不暴露存储直链（NFR-03）。"""
    links = {}
    for kind, field in (
        ("original", "original_image"),
        ("cutout", "cutout_image"),
        ("enhanced", "enhanced_image"),
        ("mask", "mask_path"),
        ("thumb", "thumb_path"),
        ("source", "source_image"),
    ):
        path = getattr(item, field)
        if path:
            # 用文件名片段作缓存版本号，重处理后客户端自动刷新
            ver = path.rsplit("/", 1)[-1][:8]
            links[kind] = f"/clothes/{item.id}/image/{kind}?v={ver}"
    return links


def _base(item: Clothes, usage, job_id) -> dict:
    cnt, last = usage or (0, None)
    return dict(
        id=item.id,
        name=item.name or "",
        category=item.category,
        color=item.color,
        color_hex=item.color_hex,
        season=item.season,
        brand=item.brand,
        note=item.note,
        favorite=bool(item.favorite),
        quality_status=item.quality_status,
        processing_status=item.processing_status,
        segmentation_method=item.segmentation_method,
        enhancement_mode=item.enhancement_mode,
        processing_notice=item.processing_notice,
        recognition_confidence=item.recognition_confidence,
        pending_fields=list(item.pending_fields or []),
        images=image_links(item),
        image_origin=item.image_origin,
        wear_count=cnt,
        last_worn=last,
        latest_job_id=job_id,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def clothes_list_out(db: Session, items: List[Clothes]) -> List[ClothesOut]:
    ids = [i.id for i in items]
    usage, jobs = usage_summary(db, ids), latest_jobs(db, ids)
    return [ClothesOut(**_base(i, usage.get(i.id), jobs.get(i.id))) for i in items]


def clothes_detail_out(db: Session, item: Clothes) -> ClothesDetailOut:
    usage = usage_summary(db, [item.id]).get(item.id)
    job = latest_jobs(db, [item.id]).get(item.id)
    return ClothesDetailOut(**_base(item, usage, job), quality_metrics=item.quality_metrics)
