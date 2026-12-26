from __future__ import annotations

import logging
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import storage
from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user, get_owned_clothes
from ..i18n import current_lang
from ..models import Clothes, LabelCorrection, ProcessingJob, UsageLog, User, utcnow
from ..pipeline.imaging import ImageValidationError, validate_and_normalize
from ..pipeline.runner import runner
from ..schemas import (
    ClothesDetailOut,
    ClothesPage,
    ClothesPatch,
    JobOut,
    ReprocessIn,
    UploadAccepted,
    UploadOut,
    UploadRejected,
)
from ..services.serialize import clothes_detail_out, clothes_list_out
from ..vocab import CATEGORIES, EDITABLE_LABELS

router = APIRouter(prefix="/clothes", tags=["clothes"])
log = logging.getLogger("wardrobe.clothes")


def _parse_box(box: Optional[str]) -> Optional[List[int]]:
    if not box:
        return None
    try:
        vals = [int(float(v)) for v in box.split(",")]
    except ValueError:
        raise HTTPException(422, "box 格式应为 x0,y0,x1,y1")
    if len(vals) != 4 or vals[2] <= vals[0] or vals[3] <= vals[1]:
        raise HTTPException(422, "box 格式应为 x0,y0,x1,y1 且 x1>x0, y1>y0")
    return vals


def create_item_from_bytes(
    db: Session, user: User, data: bytes, *, category: Optional[str] = None,
    box: Optional[List[int]] = None, extra: Optional[dict] = None,
) -> tuple[Clothes, ProcessingJob]:
    """校验 -> 保存原图 -> 创建衣物记录与处理任务（不执行算法）。"""
    norm = validate_and_normalize(data)
    return create_item_from_image(db, user, norm.image, norm.original_format, norm.original_size,
                                  category=category, box=box, extra=extra)


def create_item_from_image(
    db: Session, user: User, image, original_format: str, original_size, *, category: Optional[str] = None,
    box: Optional[List[int]] = None, extra: Optional[dict] = None, params: Optional[dict] = None,
    stem: Optional[str] = None,
) -> tuple[Clothes, ProcessingJob]:
    """已校验过的图片 -> 保存原图 -> 创建衣物记录与处理任务。params 为附加的处理参数。"""
    stem = stem or storage.new_stem()
    original = storage.save_image(user.id, stem, "original", image)
    item = Clothes(user_id=user.id, original_image=original, processing_status="queued", name="")
    confirmed = []
    if category:
        item.category = category
        confirmed.append("category")
    for k, v in (extra or {}).items():
        setattr(item, k, v)
        if k in EDITABLE_LABELS:
            confirmed.append(k)
    item.user_confirmed = confirmed
    db.add(item)
    db.flush()
    params = {**(params or {}), "original_format": original_format, "original_size": list(original_size)}
    params["lang"] = current_lang.get()  # 自动生成的名称使用上传时的界面语言
    if box:
        params["box"] = box
    job = ProcessingJob(clothes_id=item.id, kind="full", params=params)
    db.add(job)
    db.commit()
    return item, job


@router.post("/upload", response_model=UploadOut, status_code=202, summary="上传衣物图片并创建处理任务（支持批量）")
async def upload(
    files: List[UploadFile] = File(..., description="一张或多张图片"),
    category: Optional[str] = Form(None, description="可选：用户已知的类别"),
    box: Optional[str] = Form(None, description="可选（仅单张）：手动框选 x0,y0,x1,y1"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    s = get_settings()
    if len(files) > s.max_batch_files:
        raise HTTPException(413, f"单次最多上传 {s.max_batch_files} 张")
    if category is not None and category not in CATEGORIES:
        raise HTTPException(422, "未知类别")
    parsed_box = _parse_box(box)
    if parsed_box and len(files) > 1:
        raise HTTPException(422, "框选提示仅适用于单张上传")
    accepted, rejected = [], []
    for f in files:
        data = await f.read(int(s.max_upload_mb * 1024 * 1024) + 1)
        try:
            item, job = create_item_from_bytes(db, user, data, category=category, box=parsed_box)
        except ImageValidationError as e:
            rejected.append(UploadRejected(filename=f.filename, error=str(e)))
            continue
        accepted.append(UploadAccepted(clothes_id=item.id, job_id=job.id, filename=f.filename))
        runner.submit(job.id)
    if not accepted and rejected:
        raise HTTPException(422, detail={"message": "所有文件均未通过校验", "rejected": [r.model_dump() for r in rejected]})
    log.info("用户 %s 上传 %d 张（拒绝 %d 张）", user.id, len(accepted), len(rejected))
    return UploadOut(accepted=accepted, rejected=rejected)


@router.get("", response_model=ClothesPage, summary="衣物列表与筛选")
def list_clothes(
    category: Optional[str] = None,
    color: Optional[str] = None,
    season: Optional[str] = Query(None, description="季节；'all' 类衣物在任一季节筛选中都会出现"),
    q: Optional[str] = Query(None, max_length=60, description="关键字：名称/品牌/备注"),
    favorite: Optional[bool] = None,
    pending: Optional[bool] = Query(None, description="仅看有待确认标签的衣物"),
    quality_status: Optional[str] = None,
    min_wear: Optional[int] = Query(None, ge=0),
    max_wear: Optional[int] = Query(None, ge=0),
    sort: Literal["newest", "oldest", "most_worn", "least_worn", "name"] = "newest",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    wear = (
        select(UsageLog.clothes_id, func.count(UsageLog.id).label("cnt"))
        .group_by(UsageLog.clothes_id)
        .subquery()
    )
    wear_cnt = func.coalesce(wear.c.cnt, 0)
    stmt = select(Clothes).outerjoin(wear, wear.c.clothes_id == Clothes.id).where(Clothes.user_id == user.id)
    if category:
        stmt = stmt.where(Clothes.category == category)
    if color:
        stmt = stmt.where(Clothes.color == color)
    if season:
        stmt = stmt.where(or_(Clothes.season == season, Clothes.season == "all"))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Clothes.name.ilike(like), Clothes.brand.ilike(like), Clothes.note.ilike(like)))
    if favorite is not None:
        stmt = stmt.where(Clothes.favorite == favorite)
    if quality_status:
        stmt = stmt.where(Clothes.quality_status == quality_status)
    if min_wear is not None:
        stmt = stmt.where(wear_cnt >= min_wear)
    if max_wear is not None:
        stmt = stmt.where(wear_cnt <= max_wear)
    items_all = None
    if pending is not None:
        # JSON 列在 SQLite/PostgreSQL 中查询方式不同，这里在 Python 侧过滤
        items_all = [
            i for i in db.scalars(stmt).all() if bool(i.pending_fields) == pending
        ]
    order = {
        "newest": [Clothes.created_at.desc(), Clothes.id.desc()],
        "oldest": [Clothes.created_at.asc(), Clothes.id.asc()],
        "most_worn": [wear_cnt.desc(), Clothes.id.desc()],
        "least_worn": [wear_cnt.asc(), Clothes.id.desc()],
        "name": [Clothes.name.asc()],
    }[sort]
    if items_all is not None:
        ids = [i.id for i in items_all]
        stmt = stmt.where(Clothes.id.in_(ids))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(*order).offset((page - 1) * page_size).limit(page_size)).all()
    return ClothesPage(items=clothes_list_out(db, list(rows)), total=total, page=page, page_size=page_size)


@router.get("/{clothes_id}", response_model=ClothesDetailOut, summary="衣物详情")
def get_clothes(clothes_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return clothes_detail_out(db, get_owned_clothes(clothes_id, user, db))


@router.patch("/{clothes_id}", response_model=ClothesDetailOut, summary="修改标签与备注（人工校正）")
def patch_clothes(
    clothes_id: int, body: ClothesPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    item = get_owned_clothes(clothes_id, user, db)
    data = body.model_dump(exclude_unset=True)
    confirm = data.pop("confirm", None) or []
    pending = set(item.pending_fields or [])
    confirmed = set(item.user_confirmed or [])
    conf = item.recognition_confidence or {}
    for field, value in data.items():
        if field in EDITABLE_LABELS:
            old = getattr(item, field)
            if value != old:
                # FR-07：校正记录落库，作为后续模型迭代的数据来源
                db.add(LabelCorrection(
                    clothes_id=item.id, field=field, predicted_value=old,
                    predicted_confidence=conf.get(field), corrected_value=value,
                ))
            pending.discard(field)
            confirmed.add(field)
        setattr(item, field, value)
    for field in confirm:
        pending.discard(field)
        confirmed.add(field)
    item.pending_fields = sorted(pending)
    item.user_confirmed = sorted(confirmed)
    item.updated_at = utcnow()
    db.commit()
    return clothes_detail_out(db, item)


def remove_item_files(item: Clothes) -> None:
    for field in ("original_image", "cutout_image", "enhanced_image", "mask_path", "thumb_path", "source_image"):
        storage.delete_file(getattr(item, field))


@router.delete("/{clothes_id}", status_code=204, summary="删除衣物及其全部图片")
def delete_clothes(clothes_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item = get_owned_clothes(clothes_id, user, db)
    remove_item_files(item)
    db.delete(item)
    db.commit()
    return Response(status_code=204)


@router.post("/{clothes_id}/reprocess", response_model=JobOut, status_code=202, summary="重新执行分割或增强")
def reprocess(
    clothes_id: int, body: ReprocessIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    item = get_owned_clothes(clothes_id, user, db)
    if not item.original_image:
        raise HTTPException(409, "原图已删除，无法重新处理")
    running = db.scalar(
        select(ProcessingJob).where(
            ProcessingJob.clothes_id == item.id, ProcessingJob.status.in_(["queued", "running"])
        )
    )
    if running:
        raise HTTPException(409, "该衣物已有处理中的任务")
    stages = list(dict.fromkeys(body.stages))
    if "segmentation" in stages:
        stages = ["segmentation"]  # 重新分割会连带重新增强与识别
    params = {"stages": stages}
    if body.box:
        params["box"] = body.box
    if body.point:
        params["point"] = body.point
    if body.tier:
        params["tier"] = body.tier
    job = ProcessingJob(clothes_id=item.id, kind="reprocess", params=params)
    item.processing_status = "queued"
    db.add(job)
    db.commit()
    runner.submit(job.id)
    return job


ImageKind = Literal["original", "cutout", "enhanced", "mask", "thumb", "source"]
_FIELD = {
    "original": "original_image",
    "cutout": "cutout_image",
    "enhanced": "enhanced_image",
    "mask": "mask_path",
    "thumb": "thumb_path",
    "source": "source_image",
}


@router.get("/{clothes_id}/image/{kind}", summary="读取图片（需鉴权，不提供公开直链）")
def get_image(
    clothes_id: int, kind: ImageKind, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    item = get_owned_clothes(clothes_id, user, db)
    path = getattr(item, _FIELD[kind])
    data = storage.read_bytes(path)
    if data is None:
        raise HTTPException(404, "图片不存在")
    media = "image/png" if path.endswith(".png") else "image/jpeg"
    return Response(content=data, media_type=media, headers={"Cache-Control": "private, max-age=86400"})


@router.delete("/{clothes_id}/image/{kind}", response_model=ClothesDetailOut, summary="删除单张图片")
def delete_image(
    clothes_id: int,
    kind: Literal["original", "cutout", "enhanced"],
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = get_owned_clothes(clothes_id, user, db)
    field = _FIELD[kind]
    if not getattr(item, field):
        raise HTTPException(404, "图片不存在")
    remaining = [f for k, f in _FIELD.items() if k in ("original", "cutout", "enhanced") and k != kind and getattr(item, f)]
    if not remaining:
        raise HTTPException(409, "这是该衣物的最后一张图片，如需删除请直接删除衣物")
    storage.delete_file(getattr(item, field))
    setattr(item, field, None)
    if kind == "enhanced":
        item.enhancement_mode = "none"
    if kind == "cutout":
        storage.delete_file(item.mask_path)
        item.mask_path = None
    # 重建缩略图
    best = item.enhanced_image or item.cutout_image or item.original_image
    img = storage.load_image(best)
    storage.delete_file(item.thumb_path)
    item.thumb_path = storage.save_image(user.id, storage.new_stem(), "thumb", storage.make_thumbnail(img)) if img else None
    db.commit()
    return clothes_detail_out(db, item)
