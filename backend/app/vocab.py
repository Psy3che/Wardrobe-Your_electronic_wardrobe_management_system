"""标签词表：类别、色卡、季节（5.5）。键为英文，展示名为中文。"""
from __future__ import annotations

from typing import Dict, Tuple

CATEGORIES: Dict[str, str] = {
    "top": "上衣",
    "pants": "裤装",
    "skirt": "裙装",
    "outerwear": "外套",
    "dress": "连衣裙",
    "shoes": "鞋履",
    "bag": "包袋",
    "accessory": "配饰",
}

SEASONS: Dict[str, str] = {
    "spring": "春",
    "summer": "夏",
    "autumn": "秋",
    "winter": "冬",
    "all": "四季",
}

# 预设色卡（sRGB）。中性色在搭配规则中视为"百搭"。
PALETTE: Dict[str, Tuple[int, int, int]] = {
    "black": (25, 25, 25),
    "white": (245, 245, 242),
    "gray": (140, 140, 140),
    "beige": (225, 205, 170),
    "khaki": (190, 165, 120),
    "brown": (120, 80, 50),
    "red": (200, 35, 45),
    "burgundy": (120, 25, 45),
    "pink": (240, 160, 180),
    "orange": (240, 130, 40),
    "yellow": (240, 210, 60),
    "green": (60, 150, 70),
    "olive": (110, 115, 60),
    "blue": (40, 100, 200),
    "navy": (30, 40, 80),
    "lightblue": (150, 190, 230),
    "purple": (120, 60, 160),
}

COLOR_NAMES: Dict[str, str] = {
    "black": "黑色",
    "white": "白色",
    "gray": "灰色",
    "beige": "米色",
    "khaki": "卡其色",
    "brown": "棕色",
    "red": "红色",
    "burgundy": "酒红色",
    "pink": "粉色",
    "orange": "橙色",
    "yellow": "黄色",
    "green": "绿色",
    "olive": "军绿色",
    "blue": "蓝色",
    "navy": "藏青色",
    "lightblue": "浅蓝色",
    "purple": "紫色",
}

NEUTRAL_COLORS = {"black", "white", "gray", "beige", "khaki", "navy", "brown"}
EDITABLE_LABELS = ("category", "color", "season")
