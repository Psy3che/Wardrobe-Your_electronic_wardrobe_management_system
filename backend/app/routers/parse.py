"""穿搭照 / 平铺图拆分：上传一张照片 -> 预览拆出的单品 -> 勾选后批量入库。

拆分结果先作为草稿保存在用户自己的存储目录（``drafts/``）里，确认后才创建衣物记录；
取消、确认后或超过 24 小时未确认的草稿都会删除。注销账户时随用户目录一并清除。
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from PIL import Image
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import storage
from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user
from ..models import User
from ..pipeline import enhancement, imagegen, outfit
from ..pipeline.imaging import ImageValidationError, compose_rgba, pil_to_bgr, validate_and_normalize
from ..pipeline.runner import runner
from ..schemas import UploadAccepted, UploadOut
from .clothes import create_item_from_image

router = APIRouter(prefix="/parse", tags=["parse"])
log = logging.getLogger("wardrobe.parse")

DRAFT_TTL_SECONDS = 24 * 3600
_ID = re.compile(r"^[0-9a-f]{32}$")


class ParsedPiece(BaseModel):
    index: int
    category: Optional[str] = None
    color: Optional[str] = None
    description: str = ""
    box: List[int] = Field(description="单品在原照片中的位置 x0,y0,x1,y1")
    gen_status: Literal["none", "pending", "done", "failed"] = Field(
        "none", description="AI 商品图生成状态；done 时预览图为生成的商品图，否则为直接抠图")
    gen_error: Optional[str] = None


class ParseOut(BaseModel):
    parse_id: str
    mode: str
    detector: str
    width: int
    height: int
    items: List[ParsedPiece]
    notes: List[str]
    imagegen: Optional[str] = Field(None, description="商品图生成服务；为空表示只做直接抠图")


class ConfirmIn(BaseModel):
    indices: List[int] = Field(min_length=1, description="要入库的单品序号")


def _drafts_root(user_id: int) -> Path:
    d = storage.user_dir(user_id) / "drafts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _draft_dir(user_id: int, parse_id: str) -> Path:
    if not _ID.match(parse_id):
        raise HTTPException(404, "拆分结果不存在或已过期")
    d = _drafts_root(user_id) / parse_id
    if not (d / "meta.json").exists():
        raise HTTPException(404, "拆分结果不存在或已过期")
    return d


def _cleanup_old(user_id: int) -> None:
    now = time.time()
    for d in _drafts_root(user_id).iterdir():
        try:
            if d.is_dir() and now - d.stat().st_mtime > DRAFT_TTL_SECONDS:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def _preview(bgr, mask, size: int = 512) -> Image.Image:
    """白底正方形预览图。"""
    cut_bgr, cut_alpha = enhancement.to_square_canvas(bgr, mask)
    rgba = compose_rgba(cut_bgr, cut_alpha)
    bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    img = Image.alpha_composite(bg, rgba).convert("RGB")
    img.thumbnail((size, size), Image.LANCZOS)
    return img


# ---------------------------------------------------------------- AI 商品图（后台生成）
_gen_pool: Optional[ThreadPoolExecutor] = None


def _pool() -> ThreadPoolExecutor:
    global _gen_pool
    if _gen_pool is None:
        _gen_pool = ThreadPoolExecutor(max_workers=max(1, get_settings().imagegen_workers),
                                       thread_name_prefix="imagegen")
    return _gen_pool


def _gen_box(box, size, pad: float = 0.2):
    """给生成模型的参考局部：比单品外接框大一圈，保留一些上下文。"""
    w, h = size
    x0, y0, x1, y1 = box
    px, py = int((x1 - x0) * pad) + 8, int((y1 - y0) * pad) + 8
    return max(0, x0 - px), max(0, y0 - py), min(w, x1 + px), min(h, y1 + py)


def _status_path(d: Path, i: int) -> Path:
    return d / f"{i}_gen.json"


def _gen_status(d: Path, i: int) -> dict:
    p = _status_path(d, i)
    if not p.exists():
        return {"status": "none"}
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {"status": "pending"}


def _write_status(d: Path, i: int, st: dict) -> None:
    if not d.exists():
        return  # 草稿已被取消或确认
    tmp = d / f"{i}_gen.json.tmp"
    tmp.write_text(json.dumps(st, ensure_ascii=False))
    tmp.replace(_status_path(d, i))


def _gen_job(d: Path, it: dict, others: List[str]) -> None:
    i = it["index"]
    try:
        src = Image.open(d / "source.jpg").convert("RGB")
        # 参考局部只比单品稍大一点：太大会把相邻单品带进来，模型容易把两者混在一起
        crop = src.crop(_gen_box(it["box"], src.size, pad=0.08))
        img, tag = imagegen.generate(crop, it.get("description") or "", it.get("category"), others)
        if not d.exists():
            return
        img.save(d / f"{i}_gen.jpg", quality=93)
        prev = img.copy()
        prev.thumbnail((512, 512), Image.LANCZOS)
        prev.save(d / f"{i}_preview_gen.jpg", quality=88)
        _write_status(d, i, {"status": "done", "origin": tag})
    except Exception as e:  # noqa: BLE001
        log.warning("商品图生成失败（第 %d 件）：%s", i, e)
        msg = str(e) if isinstance(e, imagegen.ImageGenError) else "生成商品图失败"
        try:
            _write_status(d, i, {"status": "failed", "error": msg})
        except OSError:
            pass


def _start_generation(d: Path, meta: dict) -> None:
    if not imagegen.is_configured():
        return
    for it in meta["items"]:
        if not (it.get("description") or it.get("category")):
            continue  # 不知道是什么的单品无法描述给生成模型
        others = [o.get("description") or "" for o in meta["items"] if o["index"] != it["index"]]
        _write_status(d, it["index"], {"status": "pending"})
        _pool().submit(_gen_job, d, it, others)


def _out(parse_id: str, d: Path, meta: dict) -> "ParseOut":
    items = []
    for it in meta["items"]:
        st = _gen_status(d, it["index"])
        items.append(ParsedPiece(**{k: it[k] for k in ("index", "category", "color", "description", "box")},
                                 gen_status=st.get("status", "none"), gen_error=st.get("error")))
    return ParseOut(parse_id=parse_id, mode=meta["mode"], detector=meta["detector"], width=meta["width"],
                    height=meta["height"], notes=meta["notes"], items=items,
                    imagegen=imagegen.status() if imagegen.is_configured() else None)


def _run_parse(bgr, mode: str, d: Path) -> dict:
    res = outfit.parse(bgr, mode)  # type: ignore[arg-type]
    pieces = []
    for i, p in enumerate(res.pieces):
        x0, y0, x1, y1 = p.crop_box(bgr.shape[:2])
        crop_bgr, crop_mask = bgr[y0:y1, x0:x1], p.mask[y0:y1, x0:x1]
        Image.fromarray(crop_mask).save(d / f"{i}_mask.png")
        _preview(crop_bgr, crop_mask).save(d / f"{i}_preview.jpg", quality=88)
        pieces.append({
            "index": i, "category": p.category, "category_confidence": p.category_confidence,
            "color": p.color, "description": p.description, "description_en": p.description_en,
            "box": list(p.box), "crop": [x0, y0, x1, y1], "source": p.source,
        })
    return {"mode": mode, "detector": res.detector, "notes": res.notes, "items": pieces,
            "width": int(bgr.shape[1]), "height": int(bgr.shape[0])}


@router.post("", response_model=ParseOut, summary="拆分穿搭照或平铺图，返回单品预览（尚未入库）")
async def parse_photo(
    file: UploadFile = File(..., description="一张穿搭照或平铺图"),
    mode: Literal["outfit", "flat"] = Form("outfit", description="outfit：人物穿搭照；flat：平铺图"),
    user: User = Depends(get_current_user),
):
    s = get_settings()
    data = await file.read(int(s.max_upload_mb * 1024 * 1024) + 1)
    try:
        norm = validate_and_normalize(data)
    except ImageValidationError as e:
        raise HTTPException(422, str(e))
    _cleanup_old(user.id)
    parse_id = uuid.uuid4().hex
    d = _drafts_root(user.id) / parse_id
    d.mkdir()
    try:
        norm.image.save(d / "source.jpg", quality=95)
        meta = await run_in_threadpool(_run_parse, pil_to_bgr(norm.image), mode, d)
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        log.exception("拆分失败")
        raise HTTPException(500, "拆分失败，请换一张照片重试")
    meta["original_format"], meta["original_size"] = norm.original_format, list(norm.original_size)
    if meta["items"] and not imagegen.is_configured():
        meta["notes"].append("未配置商品图生成服务，单品图是从照片直接抠出的；配置后可生成完整的白底商品图")
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False))
    _start_generation(d, meta)
    log.info("用户 %s 拆分照片（%s）：%d 件，检测器 %s", user.id, mode, len(meta["items"]), meta["detector"])
    return _out(parse_id, d, meta)


@router.get("/{parse_id}", response_model=ParseOut, summary="查看拆分结果（含商品图生成进度）")
def get_parse(parse_id: str, user: User = Depends(get_current_user)):
    d = _draft_dir(user.id, parse_id)
    return _out(parse_id, d, json.loads((d / "meta.json").read_text()))


@router.post("/{parse_id}/regenerate/{index}", response_model=ParseOut, summary="重新生成某件单品的商品图")
def regenerate(parse_id: str, index: int, user: User = Depends(get_current_user)):
    d = _draft_dir(user.id, parse_id)
    meta = json.loads((d / "meta.json").read_text())
    it = next((x for x in meta["items"] if x["index"] == index), None)
    if it is None:
        raise HTTPException(422, "选择的单品不存在")
    if not imagegen.is_configured():
        raise HTTPException(409, "未配置商品图生成服务")
    if _gen_status(d, index).get("status") != "pending":
        others = [o.get("description") or "" for o in meta["items"] if o["index"] != index]
        for f in (f"{index}_gen.jpg", f"{index}_preview_gen.jpg"):
            (d / f).unlink(missing_ok=True)
        _write_status(d, index, {"status": "pending"})
        _pool().submit(_gen_job, d, it, others)
    return _out(parse_id, d, meta)


@router.get("/{parse_id}/preview/{index}", summary="单品预览图（白底，需鉴权）")
def preview(parse_id: str, index: int, user: User = Depends(get_current_user)):
    d = _draft_dir(user.id, parse_id)
    p = d / f"{int(index)}_preview_gen.jpg"
    if not p.exists():
        p = d / f"{int(index)}_preview.jpg"
    if not p.exists():
        raise HTTPException(404, "图片不存在")
    return Response(p.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/{parse_id}/source", summary="拆分用的原照片（需鉴权）")
def source(parse_id: str, user: User = Depends(get_current_user)):
    p = _draft_dir(user.id, parse_id) / "source.jpg"
    return Response(p.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/{parse_id}/confirm", response_model=UploadOut, status_code=202, summary="把选中的单品批量入库")
def confirm(parse_id: str, body: ConfirmIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    d = _draft_dir(user.id, parse_id)
    meta = json.loads((d / "meta.json").read_text())
    items = {it["index"]: it for it in meta["items"]}
    chosen = sorted(set(body.indices))
    if any(i not in items for i in chosen):
        raise HTTPException(422, "选择的单品不存在")
    if any(_gen_status(d, i).get("status") == "pending" for i in chosen):
        raise HTTPException(409, "还有单品正在生成商品图，请稍候再确认")
    src = Image.open(d / "source.jpg").convert("RGB")
    accepted = []
    for i in chosen:
        it = items[i]
        st = _gen_status(d, i)
        if st.get("status") == "done" and (d / f"{i}_gen.jpg").exists():
            accepted.append(_confirm_generated(db, user, d, meta, it, src, st["origin"], parse_id))
            continue
        x0, y0, x1, y1 = it["crop"]
        stem = storage.new_stem()
        # 预先算好的蒙版交给流水线的分割阶段直接使用
        seed = storage.user_dir(user.id) / f"{stem}_seed.png"
        shutil.copyfile(d / f"{i}_mask.png", seed)
        hint = {k: it.get(k) for k in ("category", "category_confidence", "description", "description_en")}
        hint["source"] = f"outfit-parse:{meta['detector']}"
        item, job = create_item_from_image(
            db, user, src.crop((x0, y0, x1, y1)), meta.get("original_format", "JPEG"), meta.get("original_size", src.size),
            params={"preset_mask": str(seed.relative_to(storage.user_dir(user.id).parent)),
                    "preset_method": "outfit" if meta["mode"] == "outfit" else "flatlay", "hint": hint,
                    "parsed_from": {"parse_id": parse_id, "index": i, "box": it["box"]}},
            stem=stem,
        )
        accepted.append(UploadAccepted(clothes_id=item.id, job_id=job.id,
                                       filename=it.get("description") or f"#{i + 1}"))
        runner.submit(job.id)
    shutil.rmtree(d, ignore_errors=True)
    log.info("用户 %s 从拆分结果入库 %d 件", user.id, len(accepted))
    return UploadOut(accepted=accepted, rejected=[])


def _confirm_generated(db, user, d: Path, meta: dict, it: dict, src: Image.Image, origin: str, parse_id: str):
    """用 AI 生成的商品图入库：生成图作为处理对象，照片里的真实局部另存为 source_image。"""
    i = it["index"]
    stem = storage.new_stem()
    source = storage.save_image(user.id, stem, "source", src.crop(_gen_box(it["box"], src.size)))
    gen = Image.open(d / f"{i}_gen.jpg").convert("RGB")
    hint = {k: it.get(k) for k in ("category", "category_confidence", "description", "description_en")}
    hint["source"] = f"outfit-parse:{meta['detector']}"
    item, job = create_item_from_image(
        db, user, gen, "JPEG", gen.size,
        extra={"source_image": source, "image_origin": origin[:80]},
        params={"hint": hint, "parsed_from": {"parse_id": parse_id, "index": i, "box": it["box"]},
                "image_origin": origin},
        stem=stem,
    )
    runner.submit(job.id)
    return UploadAccepted(clothes_id=item.id, job_id=job.id, filename=it.get("description") or f"#{i + 1}")


@router.delete("/{parse_id}", status_code=204, summary="放弃拆分结果")
def discard(parse_id: str, user: User = Depends(get_current_user)):
    shutil.rmtree(_draft_dir(user.id, parse_id), ignore_errors=True)
    return Response(status_code=204)
