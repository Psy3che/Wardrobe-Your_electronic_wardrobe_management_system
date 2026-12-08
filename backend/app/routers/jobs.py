from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, get_owned_clothes
from ..models import Clothes, ProcessingJob, User
from ..schemas import JobOut

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}", response_model=JobOut, summary="查询处理任务状态与阶段结果")
def get_job(job_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(404, "任务不存在")
    item = db.get(Clothes, job.clothes_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(404, "任务不存在")
    return job


@router.get("", response_model=List[JobOut], summary="任务列表（可按衣物或状态过滤）")
def list_jobs(
    clothes_id: Optional[int] = None,
    status: Optional[str] = None,
    limit: int = 50,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(ProcessingJob).join(Clothes).where(Clothes.user_id == user.id)
    if clothes_id is not None:
        get_owned_clothes(clothes_id, user, db)
        stmt = stmt.where(ProcessingJob.clothes_id == clothes_id)
    if status:
        stmt = stmt.where(ProcessingJob.status == status)
    return db.scalars(stmt.order_by(ProcessingJob.id.desc()).limit(min(max(limit, 1), 200))).all()
