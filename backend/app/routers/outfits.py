from __future__ import annotations

import io
from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from PIL import Image, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import storage
from ..database import get_db
from ..deps import get_current_user, get_owned_clothes
from ..models import Clothes, Outfit, OutfitItem, User
from ..schemas import OutfitIn, OutfitOut, OutfitPatch, RecommendationOut, RecommendIn
from ..services import recommend as rec
from ..services.serialize import clothes_list_out, usage_summary

router = APIRouter(prefix="/outfits", tags=["outfits"])


def _out(db: Session, o: Outfit) -> OutfitOut:
    items = [oi.clothes for oi in o.items if oi.clothes is not None]
    return OutfitOut(
        id=o.id, name=o.name, description=o.description, season=o.season, occasion=o.occasion,
        source=o.source, created_at=o.created_at, items=clothes_list_out(db, items),
        canvas=o.canvas,
        cover=f"/outfits/{o.id}/cover?v={o.cover_image.rsplit('/', 1)[-1][:8]}" if o.cover_image else None,
    )


def _owned_outfit(outfit_id: int, user: User, db: Session) -> Outfit:
    o = db.get(Outfit, outfit_id)
    if o is None or o.user_id != user.id:
        raise HTTPException(404, "穿搭不存在")
    return o


def _check_items(ids: List[int], user: User, db: Session) -> List[int]:
    ids = list(dict.fromkeys(ids))
    for cid in ids:
        get_owned_clothes(cid, user, db)
    return ids


@router.get("", response_model=List[OutfitOut], summary="穿搭列表")
def list_outfits(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Outfit).where(Outfit.user_id == user.id)
        .options(selectinload(Outfit.items).selectinload(OutfitItem.clothes))
        .order_by(Outfit.created_at.desc(), Outfit.id.desc())
    ).all()
    return [_out(db, o) for o in rows]


@router.post("", response_model=OutfitOut, status_code=201, summary="保存穿搭组合")
def create_outfit(body: OutfitIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ids = _check_items(body.clothes_ids, user, db)
    o = Outfit(user_id=user.id, name=body.name, description=body.description,
               season=body.season, occasion=body.occasion, source=body.source, canvas=body.canvas)
    o.items = [OutfitItem(clothes_id=cid) for cid in ids]
    db.add(o)
    db.commit()
    db.refresh(o)
    return _out(db, o)


@router.post("/recommend", response_model=List[RecommendationOut], summary="获取推荐搭配与理由")
def recommend(body: RecommendIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = list(db.scalars(select(Clothes).where(Clothes.user_id == user.id)).all())
    anchor = get_owned_clothes(body.anchor_clothes_id, user, db) if body.anchor_clothes_id else None
    usage = usage_summary(db, [i.id for i in items])
    wear = {cid: cnt for cid, (cnt, _) in usage.items()}
    results = rec.recommend(items, wear, season=body.season, anchor=anchor, count=body.count)
    return [
        RecommendationOut(items=clothes_list_out(db, r["items"]), score=r["score"], reasons=r["reasons"], season=r["season"])
        for r in results
    ]


@router.get("/{outfit_id}", response_model=OutfitOut, summary="穿搭详情")
def get_outfit(outfit_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _out(db, _owned_outfit(outfit_id, user, db))


@router.patch("/{outfit_id}", response_model=OutfitOut, summary="修改穿搭")
def patch_outfit(outfit_id: int, body: OutfitPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    o = _owned_outfit(outfit_id, user, db)
    data = body.model_dump(exclude_unset=True)
    ids = data.pop("clothes_ids", None)
    for k, v in data.items():
        setattr(o, k, v)
    if ids is not None:
        ids = _check_items(ids, user, db)
        o.items = [OutfitItem(clothes_id=cid) for cid in ids]
    db.commit()
    db.refresh(o)
    return _out(db, o)


@router.delete("/{outfit_id}", status_code=204, summary="删除穿搭")
def delete_outfit(outfit_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    o = _owned_outfit(outfit_id, user, db)
    cover = o.cover_image
    db.delete(o)
    db.commit()
    storage.delete_file(cover)
    return Response(status_code=204)


_MAX_COVER = 8 * 1024 * 1024


@router.put("/{outfit_id}/cover", response_model=OutfitOut, summary="上传搭配画布封面图")
async def put_cover(
    outfit_id: int, file: UploadFile = File(...), user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    o = _owned_outfit(outfit_id, user, db)
    data = await file.read(_MAX_COVER + 1)
    if len(data) > _MAX_COVER:
        raise HTTPException(413, "封面图过大")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError):
        raise HTTPException(400, "封面图不是有效的图片")
    img.thumbnail((1600, 1600))
    old = o.cover_image
    o.cover_image = storage.save_image(user.id, storage.new_stem(), "cover", img.convert("RGB"))
    db.commit()
    storage.delete_file(old)
    db.refresh(o)
    return _out(db, o)


@router.get("/{outfit_id}/cover", summary="读取搭配画布封面图（需鉴权）")
def get_cover(outfit_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    o = _owned_outfit(outfit_id, user, db)
    data = storage.read_bytes(o.cover_image)
    if data is None:
        raise HTTPException(404, "封面图不存在")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})
