"""穿搭智能推荐（FR-10 / FR-11）。

规则打分，三项准则：
1. 季节一致 —— 单品季节与目标季节一致或为四季通用；
2. 色彩协调 —— 中性色百搭；彩色之间按色相关系判断（同类色、邻近色、互补色加分，
   多于两种高饱和彩色扣分）；
3. 使用频次均衡 —— 优先推荐穿得少的单品，避免总是同几件。

每个候选组合都附带中文理由。
"""
from __future__ import annotations

import colorsys
import itertools
import random
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Tuple

from ..models import Clothes
from ..vocab import CATEGORIES, COLOR_NAMES, NEUTRAL_COLORS, PALETTE, SEASONS

COLD = {"autumn", "winter"}


def current_season(now: Optional[datetime] = None) -> str:
    m = (now or datetime.now()).month
    return {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
            6: "summer", 7: "summer", 8: "summer"}.get(m, "autumn")


def _hue(color: Optional[str]) -> Optional[float]:
    if not color or color not in PALETTE:
        return None
    r, g, b = (c / 255 for c in PALETTE[color])
    h, _, _ = colorsys.rgb_to_hsv(r, g, b)
    return h * 360


def season_ok(item: Clothes, season: str) -> bool:
    return item.season in (None, "all", season) or (
        # 春秋相近，互相通用
        {item.season, season} == {"spring", "autumn"}
    )


def color_harmony(colors: Sequence[Optional[str]]) -> Tuple[float, str]:
    chromatic = [c for c in colors if c and c not in NEUTRAL_COLORS]
    names = "、".join(COLOR_NAMES.get(c, c) for c in dict.fromkeys(c for c in colors if c))
    if not chromatic:
        return 1.0, f"全身为中性色（{names}），稳妥耐看"
    uniq = list(dict.fromkeys(chromatic))
    if len(uniq) == 1:
        return 0.95, f"以{COLOR_NAMES.get(uniq[0], uniq[0])}为唯一亮色，其余为中性色，主次分明"
    if len(uniq) > 2:
        return 0.3, f"彩色较多（{names}），视觉略杂"
    h1, h2 = _hue(uniq[0]), _hue(uniq[1])
    if h1 is None or h2 is None:
        return 0.6, f"配色：{names}"
    d = abs(h1 - h2)
    d = min(d, 360 - d)
    a, b = COLOR_NAMES.get(uniq[0]), COLOR_NAMES.get(uniq[1])
    if d <= 40:
        return 0.85, f"{a}与{b}为邻近色，过渡自然"
    if 150 <= d <= 210:
        return 0.75, f"{a}与{b}为互补色，对比鲜明"
    return 0.45, f"{a}与{b}色相关系较弱，搭配风险较高"


def _slots(items: List[Clothes], season: str) -> Dict[str, List[Clothes]]:
    by = {k: [] for k in CATEGORIES}
    for it in items:
        if it.category in by and season_ok(it, season) and it.processing_status != "failed":
            by[it.category].append(it)
    return by


def recommend(
    items: List[Clothes],
    wear_counts: Dict[int, int],
    season: Optional[str] = None,
    anchor: Optional[Clothes] = None,
    count: int = 3,
    seed: Optional[int] = None,
) -> List[Dict]:
    season = season if season in SEASONS and season != "all" else current_season()
    by = _slots(items, season)
    if anchor is not None and anchor.category in by and anchor not in by[anchor.category]:
        by[anchor.category].append(anchor)  # 指定单品即使季节不符也纳入

    bases: List[Tuple[Clothes, ...]] = []
    for top, bottom in itertools.product(by["top"], by["pants"] + by["skirt"]):
        bases.append((top, bottom))
    for dress in by["dress"]:
        bases.append((dress,))
    if not bases:
        return []

    outers = by["outerwear"] or [None]
    shoes = by["shoes"] or [None]
    bags = by["bag"] or [None]
    rng = random.Random(seed)
    max_wear = max([wear_counts.get(i.id, 0) for i in items] + [1])

    candidates = []
    for base in bases:
        for outer in outers:
            if outer is not None and season == "summer":
                continue
            for shoe in shoes:
                combo = [x for x in (*base, outer, shoe) if x is not None]
                if anchor is not None and anchor.id not in {c.id for c in combo}:
                    if anchor.category not in ("bag", "accessory"):
                        continue
                candidates.append(combo)
    if anchor is not None and anchor.category in ("bag", "accessory"):
        candidates = [c + [anchor] for c in candidates]
    elif bags != [None]:
        candidates = [c + [rng.choice(bags)] if rng.random() < 0.5 else c for c in candidates]
    if not candidates:
        return []

    scored = []
    for combo in candidates:
        reasons: List[str] = []
        # 季节
        s_match = sum(1 for c in combo if c.season in (season, "all")) / len(combo)
        season_cn = SEASONS[season]
        reasons.append(
            f"所有单品均适合{season_cn}季" if s_match == 1 else f"{int(s_match * 100)}% 的单品与{season_cn}季完全匹配，其余为相近季节"
        )
        # 色彩
        harmony, why = color_harmony([c.color for c in combo])
        reasons.append(why)
        # 频次
        wears = [wear_counts.get(c.id, 0) for c in combo]
        balance = 1 - (sum(wears) / len(wears)) / max_wear
        rarely = [c for c in combo if wear_counts.get(c.id, 0) == 0]
        if rarely:
            reasons.append(f"包含 {len(rarely)} 件尚未穿过的单品：{('、'.join(c.name for c in rarely[:2]))}")
        elif balance > 0.6:
            reasons.append("优先选择了近期较少穿着的单品，衣物使用更均衡")
        # 层次
        has_outer = any(c.category == "outerwear" for c in combo)
        layer = 1.0
        if season in COLD and not has_outer and by["outerwear"]:
            layer = 0.7
        if season in COLD and has_outer:
            reasons.append(f"{season_cn}季加一件外套，兼顾保暖")
        complete = 1.0 if any(c.category == "shoes" for c in combo) else 0.85
        score = 0.35 * s_match + 0.35 * harmony + 0.2 * balance + 0.1 * layer
        score *= complete
        score += rng.random() * 0.03  # 轻微扰动，同分时给出不同组合
        scored.append((score, combo, reasons))

    scored.sort(key=lambda t: t[0], reverse=True)
    picked, seen = [], set()
    for score, combo, reasons in scored:
        key = frozenset(c.id for c in combo)
        core = frozenset(c.id for c in combo if c.category in ("top", "pants", "skirt", "dress"))
        if key in seen or core in seen:
            continue
        seen.update({key, core})
        picked.append({"items": combo, "score": round(min(score, 1.0), 3), "reasons": reasons, "season": season})
        if len(picked) >= count:
            break
    return picked
