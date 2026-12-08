from __future__ import annotations

from collections import Counter
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user
from ..models import Clothes, LabelCorrection, Outfit, UsageLog, User, utcnow
from ..services.serialize import clothes_list_out, usage_summary

router = APIRouter(tags=["stats"])


@router.get("/stats", summary="使用频次与上传统计")
def stats(
    idle_days: Optional[int] = Query(None, ge=1, le=3650, description="闲置判定天数，默认取配置"),
    top: int = Query(5, ge=1, le=20),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    idle_days = idle_days or get_settings().idle_days
    items = list(db.scalars(select(Clothes).where(Clothes.user_id == user.id)).all())
    usage = usage_summary(db, [i.id for i in items])
    wear = {i.id: usage.get(i.id, (0, None))[0] for i in items}
    now = utcnow()

    ranked = sorted(items, key=lambda i: (-wear[i.id], i.id))
    worn = [i for i in ranked if wear[i.id] > 0][:top]
    least = sorted(items, key=lambda i: (wear[i.id], i.created_at))[:top]

    # FR-13：闲置 = 最近一次穿着（从未穿过则取入库时间）距今超过 idle_days
    idle = []
    for i in items:
        last = usage.get(i.id, (0, None))[1] or i.created_at
        days = (now - last).days
        if days >= idle_days:
            idle.append((days, i))
    idle.sort(key=lambda t: -t[0])

    uploads = Counter(i.created_at.strftime("%Y-%m") for i in items)
    total_logs = db.scalar(
        select(func.count(UsageLog.id)).join(Clothes).where(Clothes.user_id == user.id)
    ) or 0
    since = now - timedelta(days=30)
    recent_logs = db.scalar(
        select(func.count(UsageLog.id)).join(Clothes)
        .where(Clothes.user_id == user.id, UsageLog.used_at >= since)
    ) or 0
    corrections = db.scalars(
        select(LabelCorrection).join(Clothes).where(Clothes.user_id == user.id)
    ).all()
    recognized = [i for i in items if i.recognition_confidence]
    corrected_items = {c.clothes_id for c in corrections}
    return {
        "total_items": len(items),
        "total_outfits": db.scalar(select(func.count(Outfit.id)).where(Outfit.user_id == user.id)) or 0,
        "total_wear_logs": total_logs,
        "wear_logs_last_30_days": recent_logs,
        "by_category": dict(Counter(i.category or "unknown" for i in items)),
        "by_season": dict(Counter(i.season or "unknown" for i in items)),
        "by_color": dict(Counter(i.color or "unknown" for i in items)),
        "by_quality": dict(Counter(i.quality_status for i in items)),
        "uploads_by_month": dict(sorted(uploads.items())),
        "most_worn": [
            {"item": o, "wear_count": wear[o.id]} for o in clothes_list_out(db, worn)
        ],
        "least_worn": [
            {"item": o, "wear_count": wear[o.id]} for o in clothes_list_out(db, least)
        ],
        "idle_days": idle_days,
        "idle_items": [
            {"item": o, "idle_days": d} for (d, _), o in zip(idle, clothes_list_out(db, [i for _, i in idle]))
        ],
        "recognition": {
            "recognized_items": len(recognized),
            "pending_items": sum(1 for i in items if i.pending_fields),
            "corrected_items": len(corrected_items),
            "correction_rate": round(len(corrected_items) / len(recognized), 3) if recognized else 0.0,
            "corrections_by_field": dict(Counter(c.field for c in corrections)),
        },
    }
