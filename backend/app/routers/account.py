from __future__ import annotations

import io
import json
import logging
import zipfile

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import storage
from ..database import get_db
from ..deps import get_current_user
from ..models import Clothes, LabelCorrection, Outfit, ProcessingJob, UsageLog, User
from ..schemas import DeleteAccountIn
from ..security import verify_password

router = APIRouter(prefix="/account", tags=["account"])
log = logging.getLogger("wardrobe.account")


def _row(obj, fields):
    out = {}
    for f in fields:
        v = getattr(obj, f)
        out[f] = v.isoformat() if hasattr(v, "isoformat") else v
    return out


@router.get("/export", summary="导出个人数据（ZIP：JSON + 全部图片）")
def export(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    clothes = db.scalars(select(Clothes).where(Clothes.user_id == user.id)).all()
    ids = [c.id for c in clothes]
    outfits = db.scalars(select(Outfit).where(Outfit.user_id == user.id)).all()
    usage = db.scalars(select(UsageLog).where(UsageLog.clothes_id.in_(ids))).all() if ids else []
    jobs = db.scalars(select(ProcessingJob).where(ProcessingJob.clothes_id.in_(ids))).all() if ids else []
    corrections = db.scalars(select(LabelCorrection).where(LabelCorrection.clothes_id.in_(ids))).all() if ids else []

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        clothes_rows = []
        for c in clothes:
            row = _row(c, ["id", "name", "category", "color", "color_hex", "season", "brand", "note", "favorite",
                           "quality_status", "quality_metrics", "recognition_confidence", "pending_fields",
                           "segmentation_method", "enhancement_mode", "image_origin", "created_at", "updated_at"])
            row["images"] = {}
            for kind, field in (("original", "original_image"), ("cutout", "cutout_image"),
                                ("enhanced", "enhanced_image"), ("mask", "mask_path"),
                                ("source", "source_image")):
                path = getattr(c, field)
                data = storage.read_bytes(path)
                if data is not None:
                    name = f"images/{c.id}_{kind}.{path.rsplit('.', 1)[-1]}"
                    z.writestr(name, data)
                    row["images"][kind] = name
            clothes_rows.append(row)
        covers = {}
        for o in outfits:
            data = storage.read_bytes(o.cover_image)
            if data is not None:
                covers[o.id] = f"images/outfit_{o.id}_cover.jpg"
                z.writestr(covers[o.id], data)
        payload = {
            "account": _row(user, ["id", "email", "created_at"]),
            "clothes": clothes_rows,
            "outfits": [
                {**_row(o, ["id", "name", "description", "season", "occasion", "source", "created_at", "canvas"]),
                 "clothes_ids": [i.clothes_id for i in o.items], "cover_image": covers.get(o.id)}
                for o in outfits
            ],
            "usage_logs": [_row(u, ["id", "clothes_id", "used_at", "occasion"]) for u in usage],
            "processing_jobs": [
                _row(j, ["id", "clothes_id", "kind", "stage", "status", "model_version", "params",
                         "stage_results", "error", "created_at", "started_at", "finished_at"])
                for j in jobs
            ],
            "label_corrections": [
                _row(c, ["id", "clothes_id", "field", "predicted_value", "predicted_confidence",
                         "corrected_value", "created_at"])
                for c in corrections
            ],
        }
        z.writestr("wardrobe.json", json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="wardrobe-export.zip"'},
    )


@router.delete("", status_code=204, summary="注销账户并清除全部数据与图片")
def delete_account(body: DeleteAccountIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(403, "密码错误")
    uid = user.id
    db.delete(user)  # 级联删除衣物、穿搭、记录、任务
    db.commit()
    storage.delete_user_dir(uid)  # 原图、中间产物与增强结果一并清除，不留副本
    log.info("用户 %s 已注销并清除全部数据", uid)
    return Response(status_code=204)
