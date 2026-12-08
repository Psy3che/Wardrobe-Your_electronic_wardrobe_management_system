from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, get_owned_clothes
from ..models import Clothes, Outfit, UsageLog, User, utcnow
from ..schemas import UsageIn, UsageOut

router = APIRouter(prefix="/usage", tags=["usage"])


@router.post("", response_model=List[UsageOut], status_code=201, summary="记录穿着打卡（单品或整套穿搭）")
def log_usage(body: UsageIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ids = list(body.clothes_ids)
    if body.outfit_id is not None:
        o = db.get(Outfit, body.outfit_id)
        if o is None or o.user_id != user.id:
            raise HTTPException(404, "穿搭不存在")
        ids += [oi.clothes_id for oi in o.items]
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise HTTPException(422, "请至少选择一件衣物或一套穿搭")
    for cid in ids:
        get_owned_clothes(cid, user, db)
    used_at = (body.used_at.replace(tzinfo=None) if body.used_at else utcnow())
    logs = [UsageLog(clothes_id=cid, used_at=used_at, occasion=body.occasion) for cid in ids]
    db.add_all(logs)
    db.commit()
    return logs


@router.get("", response_model=List[UsageOut], summary="穿着记录")
def list_usage(
    clothes_id: Optional[int] = None,
    limit: int = 100,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(UsageLog).join(Clothes).where(Clothes.user_id == user.id)
    if clothes_id is not None:
        stmt = stmt.where(UsageLog.clothes_id == clothes_id)
    return db.scalars(stmt.order_by(UsageLog.used_at.desc()).limit(min(max(limit, 1), 500))).all()


@router.delete("/{usage_id}", status_code=204, summary="撤销一条打卡")
def delete_usage(usage_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    log = db.get(UsageLog, usage_id)
    if log is None or log.clothes.user_id != user.id:
        raise HTTPException(404, "记录不存在")
    db.delete(log)
    db.commit()
    return Response(status_code=204)
