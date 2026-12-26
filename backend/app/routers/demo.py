"""FR-15：一键导入示例衣物与穿搭数据，用于答辩现场快速展示。"""
from __future__ import annotations

import random
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..config import BACKEND_DIR
from ..database import get_db
from ..deps import get_current_user
from ..models import Outfit, OutfitItem, UsageLog, User, utcnow
from ..i18n import current_lang
from ..pipeline.runner import runner
from .clothes import create_item_from_bytes

router = APIRouter(prefix="/demo", tags=["demo"])
DEMO_DIR = BACKEND_DIR / "demo_data"

# 文件 -> (名称, 类别, 季节, 品牌)。名称/类别/季节是人工标注的参考答案，只用于评估，
# 导入时不预填，交给识别流水线自动判断（否则会被当作"用户已确认"而覆盖 AI 结果）。
DEMO_ITEMS = {
    "top-1.jpg": ("米色圆领毛衣", "top", "autumn", "Uniqlo"),
    "top-2.jpg": ("白色亚麻衬衫", "top", "summer", "Muji"),
    "top-3.jpg": ("黑色V领丝质衬衫", "top", "spring", "COS"),
    "bottom-1.jpg": ("藏青色西装裤", "pants", "all", "Zara"),
    "bottom-2.jpg": ("浅蓝色直筒牛仔裤", "pants", "all", "Levi's"),
    "dress-1.jpg": ("军绿色裹身连衣裙", "dress", "spring", "& Other Stories"),
    "outer-1.jpg": ("驼色羊毛大衣", "outerwear", "winter", "Max Mara"),
    "shoe-1.jpg": ("白色板鞋", "shoes", "all", "Common Projects"),
    "shoe-2.jpg": ("黑色切尔西靴", "shoes", "winter", "Dr. Martens"),
    "bag-1.jpg": ("棕色托特包", "bag", "all", "Longchamp"),
    "accessory-1.jpg": ("棕色皮表带手表", "accessory", "all", "Daniel Wellington"),
    "accessory-2.jpg": ("金色细项链", "accessory", "all", "Mejuri"),
}
DEMO_OUTFITS = [
    ("周末休闲", "毛衣配牛仔裤，轻松舒适", ["top-1.jpg", "bottom-2.jpg", "shoe-1.jpg"], "autumn", "休闲"),
    ("通勤正装", "黑色衬衫搭西装裤与大衣", ["top-3.jpg", "bottom-1.jpg", "outer-1.jpg", "shoe-2.jpg", "bag-1.jpg"], "winter", "通勤"),
    ("春日约会", "裹身连衣裙配白鞋与项链", ["dress-1.jpg", "shoe-1.jpg", "accessory-2.jpg"], "spring", "约会"),
]
# 按导入时的界面语言生成示例搭配的名称、描述与场合
DEMO_OUTFITS_EN = {
    "周末休闲": ("Weekend casual", "Sweater with jeans, relaxed and comfortable", "Casual"),
    "通勤正装": ("Office formal", "Black blouse with tailored trousers and a coat", "Work"),
    "春日约会": ("Spring date", "Wrap dress with white sneakers and a necklace", "Date"),
}
DEMO_NOTE = {"zh": "示例数据", "en": "Sample data"}
DEMO_OCCASIONS_EN = {"通勤": "Work", "休闲": "Casual", "约会": "Date"}


@router.post("/import", summary="一键导入示例衣物与穿搭")
def import_demo(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not DEMO_DIR.exists():
        raise HTTPException(404, "示例数据目录不存在")
    lang = current_lang.get()
    rng = random.Random(user.id)
    now = utcnow()
    created = {}
    job_ids = []
    for fname, (name, category, season, brand) in DEMO_ITEMS.items():
        path = DEMO_DIR / fname
        if not path.exists():
            continue
        item, job = create_item_from_bytes(
            db, user, path.read_bytes(),
            extra={"brand": brand, "note": DEMO_NOTE.get(lang, DEMO_NOTE["zh"])},
        )
        item.created_at = now - timedelta(days=rng.randint(20, 200))
        created[fname] = item
        job_ids.append(job.id)
    # 穿着记录：部分单品近期常穿，部分长期闲置，便于展示统计与闲置提醒
    for fname, item in created.items():
        n = {"top-1.jpg": 9, "bottom-2.jpg": 11, "shoe-1.jpg": 14, "top-3.jpg": 6, "bottom-1.jpg": 5,
             "outer-1.jpg": 4, "bag-1.jpg": 7}.get(fname, rng.randint(0, 2))
        for _ in range(n):
            used = max(now - timedelta(days=rng.randint(0, 45)), item.created_at + timedelta(days=1))
            occ = rng.choice(["通勤", "休闲", "约会", None])
            if occ and lang == "en":
                occ = DEMO_OCCASIONS_EN[occ]
            db.add(UsageLog(clothes_id=item.id, used_at=used, occasion=occ))
    for name, desc, files, season, occasion in DEMO_OUTFITS:
        if lang == "en":
            name, desc, occasion = DEMO_OUTFITS_EN[name]
        ids = [created[f].id for f in files if f in created]
        if ids:
            o = Outfit(user_id=user.id, name=name, description=desc, season=season, occasion=occasion)
            o.items = [OutfitItem(clothes_id=i) for i in ids]
            db.add(o)
    db.commit()
    for jid in job_ids:
        runner.submit(jid)
    return {"imported_items": len(created), "imported_outfits": len(DEMO_OUTFITS), "job_ids": job_ids}
