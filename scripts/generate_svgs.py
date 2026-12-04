# -*- coding: utf-8 -*-
"""为 data/wardrobe.json 中全部 38 件单品批量生成 Flat-lay 手账风专属 SVG 矢量图。

用法：python scripts/generate_svgs.py
输出：assets/svgs/<item_id>.svg（统一 300x300 透明背景）
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
WARDROBE_PATH = ROOT_DIR / "data" / "wardrobe.json"
SVG_DIR = ROOT_DIR / "assets" / "svgs"


def setup_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


# 每件单品的精准主色/阴影色/高光色/描边色配置（严格还原实物描述）
COLOR_PALETTES: dict[str, dict[str, str]] = {
    "黄绿": {"base": "#D7F338", "shade": "#B8DA1E", "hi": "#ECFF7A", "stroke": "#445214", "rib": "#C4E426"},
    "米白": {"base": "#F3EDE2", "shade": "#E5DDD0", "hi": "#FCF9F3", "stroke": "#3C3832", "rib": "#E9E1D3"},
    "奶白": {"base": "#FAF5E8", "shade": "#EDE4D1", "hi": "#FFFDF8", "stroke": "#3C3832", "rib": "#F0E7D4"},
    "白": {"base": "#FFFFFF", "shade": "#EEF1F6", "hi": "#FFFFFF", "stroke": "#323A45", "rib": "#F2F4F8"},
    "深蓝": {"base": "#2F4E78", "shade": "#213A5D", "hi": "#486B9B", "stroke": "#16263E", "rib": "#264166"},
    "浅蓝白条纹": {"base": "#F7FBFF", "shade": "#DCEBF8", "hi": "#FFFFFF", "stroke": "#2C4257", "rib": "#E8F2FC"},
    "花灰": {"base": "#B5BAC2", "shade": "#9DA3AC", "hi": "#CFD4DB", "stroke": "#2F353F", "rib": "#A7ADB6"},
    "浅花灰": {"base": "#D3D8DF", "shade": "#BCC3CC", "hi": "#E6EAF0", "stroke": "#38404B", "rib": "#C6CCD4"},
    "绿蓝格纹": {"base": "#2B624E", "shade": "#1E463A", "hi": "#3D7E66", "stroke": "#182D28", "rib": "#245242"},
    "军绿": {"base": "#5C6849", "shade": "#4A543A", "hi": "#73815D", "stroke": "#282E1F", "rib": "#525D41"},
    "浅蓝": {"base": "#9BC4E8", "shade": "#80AFDA", "hi": "#BAD8F4", "stroke": "#2C445C", "rib": "#8BB9E2"},
    "灰紫": {"base": "#9C8EA9", "shade": "#817291", "hi": "#B8ACC4", "stroke": "#332B3D", "rib": "#8D7F9C"},
    "芥末绿": {"base": "#B7AA4B", "shade": "#9B8E35", "hi": "#CFC265", "stroke": "#3B3616", "rib": "#A89B3E"},
    "雾蓝": {"base": "#7797B5", "shade": "#5F80A0", "hi": "#95B2CC", "stroke": "#253749", "rib": "#6A8AA8"},
    "炭灰": {"base": "#444A52", "shade": "#32373E", "hi": "#5C636D", "stroke": "#1B1E23", "rib": "#3A4048"},
    "深灰": {"base": "#585E67", "shade": "#454B53", "hi": "#707782", "stroke": "#1F2329", "rib": "#4D535C"},
    "紫色": {"base": "#74569C", "shade": "#5D4282", "hi": "#8F72B5", "stroke": "#2B1E3E", "rib": "#684B8E"},
    "深藏蓝": {"base": "#1E2E4A", "shade": "#152137", "hi": "#304469", "stroke": "#0F1727", "rib": "#19263F"},
    "藏蓝": {"base": "#23395D", "shade": "#182945", "hi": "#36507A", "stroke": "#111D32", "rib": "#1D3050"},
    "黑": {"base": "#2B3038", "shade": "#1B1F25", "hi": "#434A56", "stroke": "#101318", "rib": "#22272E"},
    "白灰渐变": {"base": "#F4F6F9", "shade": "#8E96A2", "hi": "#FFFFFF", "stroke": "#343B46", "rib": "#E8ECF1"},
}


def get_palette(color: str) -> dict[str, str]:
    return COLOR_PALETTES.get(color, COLOR_PALETTES["米白"])


def svg_wrap(defs: str, body: str) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300" width="300" height="300" fill="none">
  <defs>
    <filter id="dropShadow" x="-12%" y="-10%" width="124%" height="126%">
      <feDropShadow dx="0" dy="5" stdDeviation="4.5" flood-color="#1e293b" flood-opacity="0.14"/>
    </filter>
    {defs}
  </defs>
  <g filter="url(#dropShadow)">
    {body}
  </g>
</svg>
"""


def base_fabric_grad(pal: dict[str, str], grad_id: str = "fabGrad") -> str:
    return f"""<linearGradient id="{grad_id}" x1="15%" y1="5%" x2="85%" y2="95%">
      <stop offset="0%" stop-color="{pal['hi']}"/>
      <stop offset="48%" stop-color="{pal['base']}"/>
      <stop offset="100%" stop-color="{pal['shade']}"/>
    </linearGradient>"""


def heather_pattern(pat_id: str = "heatherPat", light: bool = False) -> str:
    dot_dark = "#5a6270" if not light else "#848d9b"
    dot_light = "#ffffff"
    op_dark = "0.22" if not light else "0.18"
    return f"""<pattern id="{pat_id}" width="12" height="12" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="3" r="0.8" fill="{dot_dark}" opacity="{op_dark}"/>
      <circle cx="8" cy="2" r="0.65" fill="{dot_light}" opacity="0.28"/>
      <circle cx="6" cy="7" r="0.85" fill="{dot_dark}" opacity="{op_dark}"/>
      <circle cx="11" cy="9" r="0.7" fill="{dot_light}" opacity="0.25"/>
      <circle cx="3" cy="10" r="0.6" fill="{dot_dark}" opacity="0.16"/>
      <line x1="1" y1="6" x2="4" y2="6" stroke="{dot_dark}" stroke-width="0.5" opacity="0.15"/>
      <line x1="7" y1="11" x2="10" y2="11" stroke="{dot_light}" stroke-width="0.5" opacity="0.2"/>
    </pattern>"""


def denim_twill_pattern(pat_id: str = "denimPat") -> str:
    return f"""<pattern id="{pat_id}" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(35)">
      <line x1="0" y1="0" x2="0" y2="8" stroke="#ffffff" stroke-width="0.8" opacity="0.09"/>
      <line x1="4" y1="0" x2="4" y2="8" stroke="#0d1829" stroke-width="0.9" opacity="0.16"/>
    </pattern>"""


def mini_swoosh(x: float, y: float, scale: float, fill: str) -> str:
    return (
        f'<path d="M0,4.5 C-1.5,9 2.2,11.8 7.5,9.8 L25,2.2 L9.5,6.4 '
        f'C5.6,7.4 3.2,6.0 4.0,2.8 C2.1,3.2 0.8,3.8 0,4.5 Z" '
        f'transform="translate({x},{y}) scale({scale})" fill="{fill}"/>'
    )


# ==============================================================================
# 1. 外套类（outer_001 ~ outer_006）
# ==============================================================================

def svg_outer_001(item: dict[str, Any]) -> str:
    """荧光黄绿超薄防晒衣"""
    pal = get_palette(item["color"])
    defs = base_fabric_grad(pal) + """
    <linearGradient id="sheen001" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.32"/>
      <stop offset="50%" stop-color="#ffffff" stop-opacity="0.0"/>
      <stop offset="100%" stop-color="#4d620c" stop-opacity="0.12"/>
    </linearGradient>"""
    body = f"""
    <!-- 连帽帽身 -->
    <path d="M114,52 C110,24 128,16 150,16 C172,16 190,24 186,52 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="2.3" stroke-linejoin="round"/>
    <path d="M124,48 C126,28 136,24 150,24 C164,24 174,28 176,48"
          fill="#a3c216" stroke="{pal['stroke']}" stroke-width="1.6" opacity="0.85"/>
    <!-- 宽松防晒衣主体 + 长袖 -->
    <path d="M114,50 L82,60 C64,66 50,86 42,126 L24,228 C23,234 28,238 35,239 L53,241 C58,241 62,237 64,230 L80,148 L80,256 C80,262 108,266 150,266 C192,266 220,262 220,256 L220,148 L236,230 C238,237 242,241 247,241 L265,239 C272,238 277,234 276,228 L258,126 C250,86 236,66 218,60 L186,50 C176,66 124,66 114,50 Z"
          fill="url(#fabGrad)" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    <path d="M114,50 L82,60 C64,66 50,86 42,126 L24,228 L53,241 L80,148 L80,256 C108,266 192,266 220,256 L220,148 L247,241 L276,228 L258,126 C250,86 236,66 218,60 L186,50 C176,66 124,66 114,50 Z"
          fill="url(#sheen001)"/>
    <!-- 插肩运动拼接线 -->
    <path d="M115,54 C104,84 92,114 80,144" stroke="{pal['stroke']}" stroke-width="1.4" stroke-dasharray="4,3" opacity="0.55"/>
    <path d="M185,54 C196,84 208,114 220,144" stroke="{pal['stroke']}" stroke-width="1.4" stroke-dasharray="4,3" opacity="0.55"/>
    <!-- 中央拉链与拉链头 -->
    <line x1="150" y1="62" x2="150" y2="265" stroke="{pal['stroke']}" stroke-width="2.1"/>
    <line x1="150" y1="66" x2="150" y2="262" stroke="#f7ffe0" stroke-width="1" stroke-dasharray="2,3" opacity="0.75"/>
    <rect x="147" y="64" width="6" height="11" rx="2" fill="#2c333d"/>
    <!-- 胸前轻机能反光条 + 侧拉链袋 -->
    <rect x="172" y="102" width="24" height="4" rx="2" fill="#2c333d" opacity="0.75"/>
    <rect x="172" y="109" width="14" height="2.5" rx="1.2" fill="#ffffff" opacity="0.85"/>
    <path d="M98,176 L108,224" stroke="{pal['stroke']}" stroke-width="1.9" stroke-linecap="round"/>
    <path d="M202,176 L192,224" stroke="{pal['stroke']}" stroke-width="1.9" stroke-linecap="round"/>
    <!-- 抽绳与松紧袖口 -->
    <path d="M138,60 L135,92 M162,60 L165,92" stroke="#2c333d" stroke-width="1.7" stroke-linecap="round"/>
    <line x1="27" y1="226" x2="61" y2="231" stroke="{pal['stroke']}" stroke-width="1.7" opacity="0.7"/>
    <line x1="273" y1="226" x2="239" y2="231" stroke="{pal['stroke']}" stroke-width="1.7" opacity="0.7"/>
    <path d="M82,251 C112,258 188,258 218,251" stroke="{pal['stroke']}" stroke-width="1.5" opacity="0.55"/>
    """
    return svg_wrap(defs, body)


def svg_outer_002(item: dict[str, Any]) -> str:
    """米白机能立领夹克"""
    pal = get_palette(item["color"])
    defs = base_fabric_grad(pal)
    body = f"""
    <!-- 立领机能领口 -->
    <path d="M116,54 L120,30 C134,26 166,26 180,30 L184,54 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="2.3" stroke-linejoin="round"/>
    <path d="M122,38 C136,35 164,35 178,38" stroke="{pal['stroke']}" stroke-width="1.4" opacity="0.5"/>
    <!-- 夹克主体 -->
    <path d="M116,52 L78,62 C62,67 52,86 44,124 L26,228 C25,234 30,238 38,239 L56,240 C62,240 65,236 67,228 L83,146 L83,258 C83,262 87,265 92,265 L208,265 C213,265 217,262 217,258 L217,146 L233,228 C235,236 238,240 244,240 L262,239 C270,238 275,234 274,228 L256,124 C248,86 238,67 222,62 L184,52 L176,62 L124,62 Z"
          fill="url(#fabGrad)" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    <!-- 前中挡风门襟与暗扣 -->
    <rect x="142" y="54" width="16" height="211" fill="{pal['hi']}" stroke="{pal['stroke']}" stroke-width="1.8"/>
    <circle cx="150" cy="64" r="2.6" fill="#464d57"/>
    <circle cx="150" cy="112" r="2.4" fill="#464d57"/>
    <circle cx="150" cy="162" r="2.4" fill="#464d57"/>
    <circle cx="150" cy="212" r="2.4" fill="#464d57"/>
    <circle cx="150" cy="252" r="2.4" fill="#464d57"/>
    <!-- 机能胸袋 + 翻盖口袋 -->
    <rect x="168" y="96" width="34" height="36" rx="4" fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="1.8"/>
    <path d="M168,108 L202,108" stroke="{pal['stroke']}" stroke-width="1.8"/>
    <rect x="181" y="105" width="8" height="5" rx="1.5" fill="#464d57"/>
    <!-- 左侧隐藏拉链胸袋 -->
    <line x1="100" y1="98" x2="128" y2="98" stroke="#464d57" stroke-width="2.3" stroke-linecap="round"/>
    <!-- 下摆工装翻盖大袋 -->
    <path d="M96,178 L130,178 L130,224 C130,228 127,231 123,231 L103,231 C99,231 96,228 96,224 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="1.8"/>
    <line x1="96" y1="191" x2="130" y2="191" stroke="{pal['stroke']}" stroke-width="1.7"/>
    <path d="M170,178 L204,178 L204,224 C204,228 201,231 197,231 L177,231 C173,231 170,228 170,224 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="1.8"/>
    <line x1="170" y1="191" x2="204" y2="191" stroke="{pal['stroke']}" stroke-width="1.7"/>
    <!-- 机能袖肘拼接与袖口魔术贴 -->
    <path d="M40,152 L74,158 M260,152 L226,158" stroke="{pal['stroke']}" stroke-width="1.4" opacity="0.5"/>
    <rect x="33" y="220" width="24" height="7" rx="2.5" fill="#464d57" opacity="0.75"/>
    <rect x="243" y="220" width="24" height="7" rx="2.5" fill="#464d57" opacity="0.75"/>
    """
    return svg_wrap(defs, body)


def svg_outer_003(item: dict[str, Any]) -> str:
    """深蓝牛仔长袖衬衫"""
    pal = get_palette(item["color"])
    stitch = "#D7A05B"
    defs = base_fabric_grad(pal) + denim_twill_pattern()
    shirt_path = (
        "M116,46 L74,60 C58,66 47,86 39,126 L22,226 C21,232 26,237 33,238 "
        "L54,240 C60,240 63,236 65,229 L80,148 L80,256 C80,264 106,270 150,270 "
        "C194,270 220,264 220,256 L220,148 L235,229 C237,236 240,240 246,240 "
        "L267,238 C274,237 279,232 278,226 L261,126 C253,86 242,66 226,60 "
        "L184,46 L150,70 Z"
    )
    body = f"""
    <path d="{shirt_path}" fill="url(#fabGrad)" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    <path d="{shirt_path}" fill="url(#denimPat)"/>
    <!-- 经典复古尖领 -->
    <path d="M116,46 L150,70 L184,46 L176,34 C162,38 138,38 124,34 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="2.2" stroke-linejoin="round"/>
    <path d="M116,46 L130,82 L150,70 Z" fill="{pal['base']}" stroke="{pal['stroke']}" stroke-width="2.1" stroke-linejoin="round"/>
    <path d="M184,46 L170,82 L150,70 Z" fill="{pal['base']}" stroke="{pal['stroke']}" stroke-width="2.1" stroke-linejoin="round"/>
    <!-- 前门襟 + 复古金属扣 + 驼色明线 -->
    <rect x="143" y="70" width="14" height="200" fill="{pal['base']}" stroke="{pal['stroke']}" stroke-width="1.7"/>
    <line x1="145.5" y1="74" x2="145.5" y2="266" stroke="{stitch}" stroke-width="1" stroke-dasharray="3,2.5" opacity="0.85"/>
    <line x1="154.5" y1="74" x2="154.5" y2="266" stroke="{stitch}" stroke-width="1" stroke-dasharray="3,2.5" opacity="0.85"/>
    <circle cx="150" cy="92" r="2.8" fill="#d8b982" stroke="{pal['stroke']}" stroke-width="1"/>
    <circle cx="150" cy="128" r="2.8" fill="#d8b982" stroke="{pal['stroke']}" stroke-width="1"/>
    <circle cx="150" cy="164" r="2.8" fill="#d8b982" stroke="{pal['stroke']}" stroke-width="1"/>
    <circle cx="150" cy="200" r="2.8" fill="#d8b982" stroke="{pal['stroke']}" stroke-width="1"/>
    <circle cx="150" cy="236" r="2.8" fill="#d8b982" stroke="{pal['stroke']}" stroke-width="1"/>
    <!-- 双侧工装牛仔翻盖胸袋 -->
    <path d="M95,104 L131,104 L131,142 L113,148 L95,142 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="1.9" stroke-linejoin="round"/>
    <path d="M95,104 L131,104 L131,116 L113,122 L95,116 Z"
          fill="{pal['base']}" stroke="{pal['stroke']}" stroke-width="1.7" stroke-linejoin="round"/>
    <circle cx="113" cy="115" r="2.3" fill="#d8b982"/>
    <path d="M98,140 L113,145 L128,140" stroke="{stitch}" stroke-width="1.1" stroke-dasharray="3,2"/>

    <path d="M169,104 L205,104 L205,142 L187,148 L169,142 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="1.9" stroke-linejoin="round"/>
    <path d="M169,104 L205,104 L205,116 L187,122 L169,116 Z"
          fill="{pal['base']}" stroke="{pal['stroke']}" stroke-width="1.7" stroke-linejoin="round"/>
    <circle cx="187" cy="115" r="2.3" fill="#d8b982"/>
    <path d="M172,140 L187,145 L202,140" stroke="{stitch}" stroke-width="1.1" stroke-dasharray="3,2"/>
    <!-- 肩部育克线 + 袖口明线 -->
    <path d="M74,82 L134,82 M166,82 L226,82" stroke="{stitch}" stroke-width="1.1" stroke-dasharray="3.5,2.5" opacity="0.8"/>
    <line x1="25" y1="221" x2="62" y2="226" stroke="{stitch}" stroke-width="1.4" stroke-dasharray="3,2"/>
    <line x1="275" y1="221" x2="238" y2="226" stroke="{stitch}" stroke-width="1.4" stroke-dasharray="3,2"/>
    <path d="M84,258 C112,265 188,265 216,258" stroke="{stitch}" stroke-width="1.1" stroke-dasharray="3.5,2.5" opacity="0.8"/>
    """
    return svg_wrap(defs, body)


def svg_outer_004(item: dict[str, Any]) -> str:
    """浅蓝条纹短袖衬衫"""
    pal = get_palette(item["color"])
    shirt_path = (
        "M116,48 L72,62 L24,116 L54,148 L78,126 L78,256 "
        "C78,264 106,270 150,270 C194,270 222,264 222,256 "
        "L222,126 L246,148 L276,116 L228,62 L184,48 L150,72 Z"
    )
    defs = f"""
    <pattern id="stripe004" width="12" height="12" patternUnits="userSpaceOnUse">
      <rect width="12" height="12" fill="#FAFDFF"/>
      <rect x="0" y="0" width="5.5" height="12" fill="#8BC0EA"/>
    </pattern>
    <linearGradient id="shade004" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#1e3a5f" stop-opacity="0.12"/>
    </linearGradient>"""
    body = f"""
    <path d="{shirt_path}" fill="url(#stripe004)" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    <path d="{shirt_path}" fill="url(#shade004)"/>
    <!-- 衬衫翻领 -->
    <path d="M116,48 L150,72 L184,48 L175,36 C160,40 140,40 125,36 Z"
          fill="#d4e9fa" stroke="{pal['stroke']}" stroke-width="2.1" stroke-linejoin="round"/>
    <path d="M116,48 L131,84 L150,72 Z" fill="url(#stripe004)" stroke="{pal['stroke']}" stroke-width="2.1" stroke-linejoin="round"/>
    <path d="M184,48 L169,84 L150,72 Z" fill="url(#stripe004)" stroke="{pal['stroke']}" stroke-width="2.1" stroke-linejoin="round"/>
    <!-- 白色门襟与珍珠扣 -->
    <rect x="143" y="72" width="14" height="198" fill="#F8FCFF" stroke="{pal['stroke']}" stroke-width="1.6"/>
    <circle cx="150" cy="96" r="2.6" fill="#ffffff" stroke="#7aa3c8" stroke-width="1.2"/>
    <circle cx="150" cy="132" r="2.6" fill="#ffffff" stroke="#7aa3c8" stroke-width="1.2"/>
    <circle cx="150" cy="168" r="2.6" fill="#ffffff" stroke="#7aa3c8" stroke-width="1.2"/>
    <circle cx="150" cy="204" r="2.6" fill="#ffffff" stroke="#7aa3c8" stroke-width="1.2"/>
    <circle cx="150" cy="240" r="2.6" fill="#ffffff" stroke="#7aa3c8" stroke-width="1.2"/>
    <!-- 左侧学院贴袋 -->
    <path d="M170,108 L204,108 L204,142 C204,145 201,148 198,148 L176,148 C173,148 170,145 170,142 Z"
          fill="url(#stripe004)" stroke="{pal['stroke']}" stroke-width="1.8"/>
    <line x1="170" y1="115" x2="204" y2="115" stroke="{pal['stroke']}" stroke-width="1.3" opacity="0.6"/>
    <!-- 袖口折边 -->
    <line x1="29" y1="112" x2="57" y2="142" stroke="{pal['stroke']}" stroke-width="1.4" opacity="0.45"/>
    <line x1="271" y1="112" x2="243" y2="142" stroke="{pal['stroke']}" stroke-width="1.4" opacity="0.45"/>
    """
    return svg_wrap(defs, body)


def svg_outer_005(item: dict[str, Any]) -> str:
    """花灰Nike加绒拉链卫衣"""
    pal = get_palette(item["color"])
    defs = base_fabric_grad(pal) + heather_pattern("heather005")
    body_path = (
        "M114,54 L78,64 C62,70 50,88 42,126 L26,226 C25,232 30,237 37,238 "
        "L56,240 C62,240 65,236 67,229 L82,148 L82,256 C82,262 86,265 92,265 "
        "L208,265 C214,265 218,262 218,256 L218,148 L233,229 C235,236 238,240 244,240 "
        "L263,238 C270,237 275,232 274,226 L258,126 C250,88 238,70 222,64 "
        "L186,54 C174,68 126,68 114,54 Z"
    )
    body = f"""
    <!-- 加厚连帽 -->
    <path d="M110,56 C106,24 126,14 150,14 C174,14 194,24 190,56 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="2.3" stroke-linejoin="round"/>
    <path d="M122,52 C124,28 136,23 150,23 C164,23 176,28 178,52"
          fill="#8c929c" stroke="{pal['stroke']}" stroke-width="1.6"/>
    <!-- 卫衣主体 -->
    <path d="{body_path}" fill="url(#fabGrad)" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    <path d="{body_path}" fill="url(#heather005)"/>
    <!-- 螺纹袖口与下摆 -->
    <path d="M27,218 L66,223 L64,236 L30,237 Z" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="1.8"/>
    <path d="M273,218 L234,223 L236,236 L270,237 Z" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="1.8"/>
    <rect x="82" y="246" width="136" height="19" rx="4" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="2"/>
    <!-- 前中金属拉链 -->
    <line x1="150" y1="64" x2="150" y2="265" stroke="{pal['stroke']}" stroke-width="2.4"/>
    <line x1="150" y1="68" x2="150" y2="262" stroke="#e2e8f0" stroke-width="1.2" stroke-dasharray="2.5,2.5"/>
    <rect x="146.5" y="66" width="7" height="11" rx="2" fill="#475569"/>
    <!-- 分体袋鼠口袋 -->
    <path d="M96,184 L142,184 L142,236 L98,236 C96,222 96,198 96,184 Z"
          fill="{pal['shade']}" opacity="0.55" stroke="{pal['stroke']}" stroke-width="1.8"/>
    <path d="M204,184 L158,184 L158,236 L202,236 C204,222 204,198 204,184 Z"
          fill="{pal['shade']}" opacity="0.55" stroke="{pal['stroke']}" stroke-width="1.8"/>
    <!-- 白色连帽抽绳 -->
    <path d="M137,62 L134,104 M163,62 L166,104" stroke="#f8fafc" stroke-width="2.6" stroke-linecap="round"/>
    <path d="M137,62 L134,104 M163,62 L166,104" stroke="{pal['stroke']}" stroke-width="0.9" stroke-linecap="round"/>
    <!-- 左胸 Nike Swoosh -->
    {mini_swoosh(170, 102, 1.05, "#1f242c")}
    """
    return svg_wrap(defs, body)


def svg_outer_006(item: dict[str, Any]) -> str:
    """绿蓝格纹短袖衬衫"""
    pal = get_palette(item["color"])
    shirt_path = (
        "M116,48 L72,62 L24,116 L54,148 L78,126 L78,256 "
        "C78,264 106,270 150,270 C194,270 222,264 222,256 "
        "L222,126 L246,148 L276,116 L228,62 L184,48 L150,72 Z"
    )
    defs = """
    <pattern id="plaid006" width="28" height="28" patternUnits="userSpaceOnUse">
      <rect width="28" height="28" fill="#2E6B53"/>
      <rect x="0" y="0" width="12" height="28" fill="#1E3A5F" opacity="0.72"/>
      <rect x="0" y="0" width="28" height="12" fill="#1E3A5F" opacity="0.62"/>
      <line x1="6" y1="0" x2="6" y2="28" stroke="#E8E2CF" stroke-width="1.4" opacity="0.75"/>
      <line x1="0" y1="6" x2="28" y2="6" stroke="#E8E2CF" stroke-width="1.4" opacity="0.75"/>
      <line x1="20" y1="0" x2="20" y2="28" stroke="#5EA683" stroke-width="1.6" opacity="0.55"/>
      <line x1="0" y1="20" x2="28" y2="20" stroke="#5EA683" stroke-width="1.6" opacity="0.55"/>
    </pattern>
    <linearGradient id="shade006" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="#0f172a" stop-opacity="0.22"/>
    </linearGradient>"""
    body = f"""
    <path d="{shirt_path}" fill="url(#plaid006)" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    <path d="{shirt_path}" fill="url(#shade006)"/>
    <!-- 复古翻领 -->
    <path d="M116,48 L150,72 L184,48 L175,36 C160,40 140,40 125,36 Z"
          fill="#1b344d" stroke="{pal['stroke']}" stroke-width="2.1" stroke-linejoin="round"/>
    <path d="M116,48 L131,84 L150,72 Z" fill="url(#plaid006)" stroke="{pal['stroke']}" stroke-width="2.1" stroke-linejoin="round"/>
    <path d="M184,48 L169,84 L150,72 Z" fill="url(#plaid006)" stroke="{pal['stroke']}" stroke-width="2.1" stroke-linejoin="round"/>
    <!-- 门襟与复古深色扣 -->
    <rect x="143" y="72" width="14" height="198" fill="url(#plaid006)" stroke="{pal['stroke']}" stroke-width="1.7"/>
    <circle cx="150" cy="96" r="2.7" fill="#d9cfb8" stroke="#182d28" stroke-width="1"/>
    <circle cx="150" cy="132" r="2.7" fill="#d9cfb8" stroke="#182d28" stroke-width="1"/>
    <circle cx="150" cy="168" r="2.7" fill="#d9cfb8" stroke="#182d28" stroke-width="1"/>
    <circle cx="150" cy="204" r="2.7" fill="#d9cfb8" stroke="#182d28" stroke-width="1"/>
    <circle cx="150" cy="240" r="2.7" fill="#d9cfb8" stroke="#182d28" stroke-width="1"/>
    <!-- 左胸格纹口袋 -->
    <path d="M170,108 L204,108 L204,142 C204,145 201,148 198,148 L176,148 C173,148 170,145 170,142 Z"
          fill="url(#plaid006)" stroke="{pal['stroke']}" stroke-width="1.9"/>
    """
    return svg_wrap(defs, body)


# ==============================================================================
# 2. 上衣类（短袖T恤 / Polo / 长袖T / 卫衣 / 连帽卫衣 / 无袖卫衣）
# ==============================================================================

def render_short_tee(
    item: dict[str, Any],
    chest_art: str = "",
    extra_defs: str = "",
    fill_override: str | None = None,
    drop_shoulder: bool = False,
) -> str:
    pal = get_palette(item["color"])
    fit = item.get("fit", "宽松")
    # 宽松落肩版型更廓形
    if fit == "宽松":
        tee_path = (
            "M118,46 L68,62 L22,116 L54,148 L76,128 L76,258 "
            "C76,263 80,266 86,266 L214,266 C220,266 224,263 224,258 "
            "L224,128 L246,148 L278,116 L232,62 L182,46 "
            "C172,62 128,62 118,46 Z"
        )
    else:
        tee_path = (
            "M120,46 L78,60 L34,112 L64,142 L84,124 L84,258 "
            "C84,263 88,266 94,266 L206,266 C212,266 216,263 216,258 "
            "L216,124 L236,142 L266,112 L222,60 L180,46 "
            "C170,62 130,62 120,46 Z"
        )

    defs = base_fabric_grad(pal) + extra_defs
    fill_attr = fill_override or "url(#fabGrad)"

    drop_seams = ""
    if drop_shoulder:
        drop_seams = f"""
        <path d="M68,62 C64,86 64,108 76,128" stroke="{pal['stroke']}" stroke-width="1.5" opacity="0.45"/>
        <path d="M232,62 C236,86 236,108 224,128" stroke="{pal['stroke']}" stroke-width="1.5" opacity="0.45"/>
        """

    body = f"""
    <!-- 后领口内衬 -->
    <path d="M118,46 C132,38 168,38 182,46 C172,64 128,64 118,46 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="2"/>
    <!-- T恤主体 -->
    <path d="{tee_path}" fill="{fill_attr}" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    <!-- 罗纹圆领 -->
    <path d="M114,48 C126,70 174,70 186,48" fill="none" stroke="{pal['stroke']}" stroke-width="2.1" stroke-linecap="round"/>
    <path d="M118,46 C129,64 171,64 182,46" fill="none" stroke="{pal['rib']}" stroke-width="5" opacity="0.7"/>
    <path d="M118,46 C129,64 171,64 182,46" fill="none" stroke="{pal['stroke']}" stroke-width="2"/>
    {drop_seams}
    <!-- 轻微褶皱高光与双针下摆车线 -->
    <path d="M88,150 C92,188 90,224 88,250" stroke="#ffffff" stroke-width="2.5" stroke-linecap="round" opacity="0.18"/>
    <path d="M212,150 C208,188 210,224 212,250" stroke="#0f172a" stroke-width="2.2" stroke-linecap="round" opacity="0.08"/>
    <line x1="80" y1="256" x2="220" y2="256" stroke="{pal['stroke']}" stroke-width="1.2" stroke-dasharray="3,3" opacity="0.38"/>
    <line x1="28" y1="112" x2="58" y2="142" stroke="{pal['stroke']}" stroke-width="1.2" stroke-dasharray="3,2.5" opacity="0.35"/>
    <line x1="272" y1="112" x2="242" y2="142" stroke="{pal['stroke']}" stroke-width="1.2" stroke-dasharray="3,2.5" opacity="0.35"/>
    {chest_art}
    """
    return svg_wrap(defs, body)


def svg_top_001(item: dict[str, Any]) -> str:
    """军绿落肩短袖T恤"""
    return render_short_tee(item, drop_shoulder=True)


def svg_top_002(item: dict[str, Any]) -> str:
    """浅蓝圆领短袖T恤"""
    return render_short_tee(item, drop_shoulder=False)


def svg_top_003(item: dict[str, Any]) -> str:
    """奶白手绘小狗短袖T恤"""
    dog_art = """
    <!-- 胸口手绘简笔小狗 -->
    <g transform="translate(150,142)" stroke="#38342e" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" fill="none">
      <!-- 身体与小尾巴 -->
      <path d="M-22,12 C-24,26 -14,34 4,34 C18,34 26,26 24,14 C22,6 14,4 6,4" fill="#fffaf0"/>
      <path d="M23,14 C31,10 34,2 30,-2" />
      <!-- 小爪子 -->
      <path d="M-12,32 L-12,42 M-4,33 L-4,42 M12,33 L12,42 M19,30 L20,40"/>
      <!-- 圆圆脑袋与垂耳 -->
      <circle cx="-12" cy="-6" r="17" fill="#fffaf0"/>
      <path d="M-27,-10 C-36,-4 -36,10 -28,14 C-23,16 -20,8 -22,-2" fill="#e5d4be"/>
      <path d="M3,-12 C12,-6 12,8 5,12 C0,14 -2,6 -1,-2" fill="#e5d4be"/>
      <!-- 眼睛、鼻子与小舌头 -->
      <circle cx="-18" cy="-8" r="1.8" fill="#38342e"/>
      <circle cx="-6" cy="-8" r="1.8" fill="#38342e"/>
      <ellipse cx="-12" cy="-1" rx="3.2" ry="2.2" fill="#38342e"/>
      <path d="M-15,3 Q-12,7 -9,3"/>
      <path d="M-13.5,5 C-13.5,9 -10.5,9 -10.5,5" fill="#ea7a7a" stroke="#c05252" stroke-width="1.2"/>
    </g>
    """
    return render_short_tee(item, chest_art=dog_art, drop_shoulder=True)


def svg_top_005(item: dict[str, Any]) -> str:
    """白色CHILD HOOD短袖T恤"""
    art = """
    <g transform="translate(150,136)" text-anchor="middle">
      <text x="0" y="-6" font-family="Arial, Helvetica, DejaVu Sans, sans-serif" font-size="18" font-weight="800" letter-spacing="2.2" fill="#243042">CHILD</text>
      <text x="0" y="15" font-family="Arial, Helvetica, DejaVu Sans, sans-serif" font-size="18" font-weight="800" letter-spacing="2.2" fill="#243042">HOOD</text>
      <line x1="-32" y1="24" x2="32" y2="24" stroke="#5b7396" stroke-width="2" stroke-linecap="round"/>
    </g>
    """
    return render_short_tee(item, chest_art=art, drop_shoulder=True)


def svg_top_006(item: dict[str, Any]) -> str:
    """米白SUPERBOY短袖T恤"""
    art = """
    <g transform="translate(150,136)" text-anchor="middle">
      <rect x="-48" y="-20" width="96" height="32" rx="6" fill="#8f3831" opacity="0.1"/>
      <text x="0" y="2" font-family="Arial, Helvetica, DejaVu Sans, sans-serif" font-size="16" font-weight="900" letter-spacing="1.2" fill="#8f3831">SUPERBOY</text>
      <polygon points="0,12 2.4,17 8,17.5 3.8,21 5,26.5 0,23.6 -5,26.5 -3.8,21 -8,17.5 -2.4,17" fill="#c97a38"/>
    </g>
    """
    return render_short_tee(item, chest_art=art, drop_shoulder=True)


def svg_top_007(item: dict[str, Any]) -> str:
    """米白大树印花短袖T恤"""
    art = """
    <g transform="translate(150,148)">
      <!-- 树冠层次 -->
      <circle cx="0" cy="-24" r="24" fill="#527b56"/>
      <circle cx="-18" cy="-12" r="18" fill="#689469"/>
      <circle cx="18" cy="-12" r="18" fill="#466b4a"/>
      <circle cx="0" cy="-10" r="20" fill="#77a375"/>
      <!-- 树干与枝丫 -->
      <path d="M-5,4 L-7,38 L7,38 L5,4 Z" fill="#5d4636"/>
      <path d="M0,12 L-14,-4 M0,8 L14,-6" stroke="#5d4636" stroke-width="3.2" stroke-linecap="round"/>
      <!-- 地面小草线 -->
      <path d="M-28,39 Q0,34 28,39" stroke="#527b56" stroke-width="2.2" stroke-linecap="round"/>
    </g>
    """
    return render_short_tee(item, chest_art=art, drop_shoulder=True)


def svg_top_008(item: dict[str, Any]) -> str:
    """白色Trip印花短袖T恤"""
    art = """
    <g transform="translate(150,142)" text-anchor="middle">
      <text x="2" y="4" font-family="Georgia, Times New Roman, serif" font-style="italic" font-size="34" font-weight="800" fill="#1e293b" opacity="0.22">Trip</text>
      <text x="0" y="2" font-family="Georgia, Times New Roman, serif" font-style="italic" font-size="34" font-weight="800" fill="#2563eb">Trip</text>
      <path d="M-36,14 Q-12,8 0,14 T36,14" stroke="#1e293b" stroke-width="2.2" stroke-linecap="round"/>
    </g>
    """
    return render_short_tee(item, chest_art=art, drop_shoulder=True)


def svg_top_009(item: dict[str, Any]) -> str:
    """灰紫扎染短袖T恤"""
    pal = get_palette(item["color"])
    tee_path = (
        "M118,46 L68,62 L22,116 L54,148 L76,128 L76,258 "
        "C76,263 80,266 86,266 L214,266 C220,266 224,263 224,258 "
        "L224,128 L246,148 L278,116 L232,62 L182,46 "
        "C172,62 128,62 118,46 Z"
    )
    extra_defs = f"""
    <clipPath id="clip009"><path d="{tee_path}"/></clipPath>
    <radialGradient id="td1" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#e8e2ef" stop-opacity="0.82"/>
      <stop offset="55%" stop-color="#9b8ba9" stop-opacity="0.35"/>
      <stop offset="100%" stop-color="#6b587e" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="td2" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#5d4b70" stop-opacity="0.72"/>
      <stop offset="65%" stop-color="#7c6b8f" stop-opacity="0.3"/>
      <stop offset="100%" stop-color="#7c6b8f" stop-opacity="0"/>
    </radialGradient>"""
    tie_dye = """
    <g clip-path="url(#clip009)">
      <circle cx="110" cy="116" r="56" fill="url(#td1)"/>
      <circle cx="192" cy="150" r="64" fill="url(#td2)"/>
      <circle cx="122" cy="218" r="58" fill="url(#td2)"/>
      <circle cx="176" cy="228" r="48" fill="url(#td1)"/>
      <circle cx="54" cy="112" r="34" fill="url(#td1)"/>
      <circle cx="244" cy="118" r="36" fill="url(#td2)"/>
      <circle cx="152" cy="146" r="32" fill="url(#td1)"/>
    </g>
    """
    return render_short_tee(item, chest_art=tie_dye, extra_defs=extra_defs, drop_shoulder=True)


def svg_top_010(item: dict[str, Any]) -> str:
    """芥末绿人物印花T恤"""
    art = """
    <g transform="translate(150,148)">
      <!-- 复古艺术海报框 -->
      <rect x="-30" y="-36" width="60" height="72" rx="4" fill="#f6f0de" stroke="#3b3616" stroke-width="2"/>
      <!-- 抽象文艺人物剪影 -->
      <circle cx="0" cy="-14" r="11" fill="#c76542"/>
      <path d="M-8,-16 C-6,-24 8,-24 10,-15 C6,-18 -4,-18 -8,-16 Z" fill="#2d2922"/>
      <path d="M-20,30 C-18,8 -10,0 0,0 C10,0 18,8 20,30 Z" fill="#2d2922"/>
      <path d="M-12,10 C-4,16 6,16 14,10" stroke="#e4b449" stroke-width="3" stroke-linecap="round"/>
      <circle cx="14" cy="-22" r="5" fill="#e4b449" opacity="0.85"/>
    </g>
    """
    return render_short_tee(item, chest_art=art, drop_shoulder=True)


def svg_top_011(item: dict[str, Any]) -> str:
    """雾蓝马球刺绣Polo衫（合身）"""
    pal = get_palette(item["color"])
    defs = base_fabric_grad(pal)
    polo_path = (
        "M120,46 L80,60 L36,112 L64,140 L84,122 L84,258 "
        "C84,263 88,266 94,266 L206,266 C212,266 216,263 216,258 "
        "L216,122 L236,140 L264,112 L220,60 L180,46 L150,68 Z"
    )
    body = f"""
    <path d="{polo_path}" fill="url(#fabGrad)" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    <!-- Polo 翻领 + 两粒扣短门襟 -->
    <path d="M120,46 L150,68 L180,46 L172,34 C158,38 142,38 128,34 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="2.1" stroke-linejoin="round"/>
    <path d="M120,46 L132,78 L150,68 Z" fill="{pal['base']}" stroke="{pal['stroke']}" stroke-width="2" stroke-linejoin="round"/>
    <path d="M180,46 L168,78 L150,68 Z" fill="{pal['base']}" stroke="{pal['stroke']}" stroke-width="2" stroke-linejoin="round"/>
    <rect x="144" y="68" width="12" height="50" rx="2" fill="{pal['hi']}" stroke="{pal['stroke']}" stroke-width="1.6"/>
    <circle cx="150" cy="84" r="2.4" fill="#edf4fa" stroke="{pal['stroke']}" stroke-width="1"/>
    <circle cx="150" cy="103" r="2.4" fill="#edf4fa" stroke="{pal['stroke']}" stroke-width="1"/>
    <!-- 袖口罗纹 -->
    <path d="M36,112 L64,140 L70,134 L42,106 Z" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="1.6"/>
    <path d="M264,112 L236,140 L230,134 L258,106 Z" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="1.6"/>
    <!-- 左胸精致马球小刺绣 -->
    <g transform="translate(182,110)" fill="#1c2f47">
      <ellipse cx="0" cy="2" rx="6.5" ry="3.2"/>
      <path d="M5,0 L8,-4 L9,-1 M-4,4 L-6,10 M-1,4 L0,10 M3,4 L5,10 M5,4 L7,9" stroke="#1c2f47" stroke-width="1.4" stroke-linecap="round"/>
      <circle cx="0" cy="-4.5" r="2.1"/>
      <line x1="1" y1="-4" x2="7" y2="-11" stroke="#1c2f47" stroke-width="1.2" stroke-linecap="round"/>
    </g>
    <line x1="88" y1="256" x2="212" y2="256" stroke="{pal['stroke']}" stroke-width="1.2" stroke-dasharray="3,3" opacity="0.4"/>
    """
    return svg_wrap(defs, body)


def render_long_sleeve_top(
    item: dict[str, Any],
    is_sweatshirt: bool = False,
    chest_art: str = "",
) -> str:
    pal = get_palette(item["color"])
    fit = item.get("fit", "微宽松")
    if fit == "合身":
        body_x1, body_x2 = 86, 214
        sh_x1, sh_x2 = 82, 218
    elif fit == "宽松":
        body_x1, body_x2 = 76, 224
        sh_x1, sh_x2 = 72, 228
    else:
        body_x1, body_x2 = 80, 220
        sh_x1, sh_x2 = 76, 224

    top_path = (
        f"M118,48 L{sh_x1},60 C62,66 50,86 42,126 L26,228 C25,234 30,238 37,239 "
        f"L56,240 C61,240 65,236 67,229 L{body_x1},146 L{body_x1},256 "
        f"C{body_x1},262 {body_x1+4},265 {body_x1+10},265 L{body_x2-10},265 "
        f"C{body_x2-4},265 {body_x2},262 {body_x2},256 L{body_x2},146 "
        f"L233,229 C235,236 239,240 244,240 L263,239 C270,238 275,234 274,228 "
        f"L258,126 C250,86 238,66 {sh_x2},60 L182,48 C172,64 128,64 118,48 Z"
    )
    defs = base_fabric_grad(pal)
    rib_block = ""
    if is_sweatshirt:
        rib_block = f"""
        <!-- 卫衣螺纹袖口、下摆与领口小三角 -->
        <path d="M27,219 L66,224 L64,237 L30,238 Z" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="1.8"/>
        <path d="M273,219 L234,224 L236,237 L270,238 Z" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="1.8"/>
        <rect x="{body_x1}" y="246" width="{body_x2 - body_x1}" height="19" rx="4" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="2"/>
        <path d="M140,68 L150,80 L160,68" fill="none" stroke="{pal['stroke']}" stroke-width="1.5" opacity="0.55"/>
        """
    else:
        rib_block = f"""
        <line x1="{body_x1+4}" y1="256" x2="{body_x2-4}" y2="256" stroke="{pal['stroke']}" stroke-width="1.2" stroke-dasharray="3,3" opacity="0.38"/>
        <line x1="29" y1="227" x2="62" y2="231" stroke="{pal['stroke']}" stroke-width="1.2" opacity="0.4"/>
        <line x1="271" y1="227" x2="238" y2="231" stroke="{pal['stroke']}" stroke-width="1.2" opacity="0.4"/>
        """

    body = f"""
    <path d="M118,48 C132,39 168,39 182,48 C172,66 128,66 118,48 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="2"/>
    <path d="{top_path}" fill="url(#fabGrad)" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    <!-- 罗纹领口 -->
    <path d="M114,50 C126,72 174,72 186,50" fill="none" stroke="{pal['stroke']}" stroke-width="2.2" stroke-linecap="round"/>
    <path d="M118,48 C129,66 171,66 182,48" fill="none" stroke="{pal['rib']}" stroke-width="5.5" opacity="0.8"/>
    <path d="M118,48 C129,66 171,66 182,48" fill="none" stroke="{pal['stroke']}" stroke-width="2"/>
    {rib_block}
    <path d="M{body_x1+10},148 C{body_x1+14},186 {body_x1+12},216 {body_x1+10},240" stroke="#ffffff" stroke-width="2.4" stroke-linecap="round" opacity="0.16"/>
    {chest_art}
    """
    return svg_wrap(defs, body)


def svg_top_015(item: dict[str, Any]) -> str:
    """白色长袖打底T恤"""
    return render_long_sleeve_top(item, is_sweatshirt=False)


def svg_top_016(item: dict[str, Any]) -> str:
    """炭灰Jordan长袖卫衣"""
    jumpman = """
    <!-- 胸口简约 Jumpman 剪影 -->
    <g transform="translate(178,108)" fill="#e8edf5">
      <circle cx="0" cy="-8" r="2.6"/>
      <path d="M-9,-12 L-1,-4 L9,-9 M0,-5 L-1,3 M-1,3 L-8,11 M-1,3 L7,10" stroke="#e8edf5" stroke-width="2.2" stroke-linecap="round"/>
      <circle cx="-10" cy="-13" r="2.2" fill="#dc2626"/>
    </g>
    """
    return render_long_sleeve_top(item, is_sweatshirt=True, chest_art=jumpman)


def svg_top_017(item: dict[str, Any]) -> str:
    """白色绿格小熊长袖T恤"""
    bear_art = """
    <g transform="translate(150,144)">
      <!-- 绿格小熊造型 -->
      <circle cx="-14" cy="-24" r="8" fill="#8b6240" stroke="#2d241d" stroke-width="1.8"/>
      <circle cx="14" cy="-24" r="8" fill="#8b6240" stroke="#2d241d" stroke-width="1.8"/>
      <circle cx="0" cy="-12" r="17" fill="#a2754e" stroke="#2d241d" stroke-width="1.9"/>
      <ellipse cx="0" cy="-7" rx="7" ry="5.5" fill="#ebd9c0"/>
      <circle cx="-6" cy="-14" r="1.8" fill="#2d241d"/>
      <circle cx="6" cy="-14" r="1.8" fill="#2d241d"/>
      <ellipse cx="0" cy="-9" rx="2.8" ry="2" fill="#2d241d"/>
      <!-- 绿色格纹毛衣身体 -->
      <rect x="-18" y="4" width="36" height="32" rx="10" fill="#2f7050" stroke="#2d241d" stroke-width="1.9"/>
      <line x1="-18" y1="15" x2="18" y2="15" stroke="#183d2c" stroke-width="2.4"/>
      <line x1="-18" y1="26" x2="18" y2="26" stroke="#c8e3cf" stroke-width="1.4"/>
      <line x1="-6" y1="4" x2="-6" y2="36" stroke="#183d2c" stroke-width="2.4"/>
      <line x1="6" y1="4" x2="6" y2="36" stroke="#c8e3cf" stroke-width="1.4"/>
    </g>
    """
    return render_long_sleeve_top(item, is_sweatshirt=False, chest_art=bear_art)


def svg_top_018(item: dict[str, Any]) -> str:
    """深灰GIANTS圆领卫衣"""
    art = """
    <g transform="translate(150,136)" text-anchor="middle">
      <text x="0" y="6" font-family="Arial Black, Arial, DejaVu Sans, sans-serif" font-size="22" font-weight="900" letter-spacing="1.6" fill="#e56d32" stroke="#f5eee0" stroke-width="1.1">GIANTS</text>
      <line x1="-42" y1="16" x2="42" y2="16" stroke="#f5eee0" stroke-width="1.6" opacity="0.7"/>
    </g>
    """
    return render_long_sleeve_top(item, is_sweatshirt=True, chest_art=art)


def svg_top_020(item: dict[str, Any]) -> str:
    """奶白GLASGOW连帽卫衣"""
    pal = get_palette(item["color"])
    defs = base_fabric_grad(pal)
    hoodie_path = (
        "M114,54 L78,64 C62,70 50,88 42,126 L26,226 C25,232 30,237 37,238 "
        "L56,240 C62,240 65,236 67,229 L82,148 L82,256 C82,262 86,265 92,265 "
        "L208,265 C214,265 218,262 218,256 L218,148 L233,229 C235,236 238,240 244,240 "
        "L263,238 C270,237 275,232 274,226 L258,126 C250,88 238,70 222,64 "
        "L186,54 C174,68 126,68 114,54 Z"
    )
    body = f"""
    <!-- 连帽 -->
    <path d="M110,56 C106,24 126,14 150,14 C174,14 194,24 190,56 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="2.3" stroke-linejoin="round"/>
    <path d="M122,52 C124,28 136,23 150,23 C164,23 176,28 178,52"
          fill="#dfd5c0" stroke="{pal['stroke']}" stroke-width="1.6"/>
    <!-- 卫衣主体 -->
    <path d="{hoodie_path}" fill="url(#fabGrad)" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    <!-- 螺纹袖口与下摆 -->
    <path d="M27,218 L66,223 L64,236 L30,237 Z" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="1.8"/>
    <path d="M273,218 L234,223 L236,236 L270,237 Z" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="1.8"/>
    <rect x="82" y="246" width="136" height="19" rx="4" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="2"/>
    <!-- 抽绳 -->
    <path d="M137,62 L134,102 M163,62 L166,102" stroke="{pal['stroke']}" stroke-width="2.2" stroke-linecap="round"/>
    <!-- 学院风 GLASGOW 印花 -->
    <text x="150" y="132" text-anchor="middle" font-family="Georgia, Times New Roman, serif" font-size="18.5" font-weight="800" letter-spacing="1.4" fill="#234d3b">GLASGOW</text>
    <line x1="112" y1="140" x2="188" y2="140" stroke="#234d3b" stroke-width="1.4" opacity="0.7"/>
    <!-- 袋鼠口袋 -->
    <path d="M108,182 L192,182 L202,236 L98,236 Z"
          fill="{pal['shade']}" opacity="0.58" stroke="{pal['stroke']}" stroke-width="1.9" stroke-linejoin="round"/>
    """
    return svg_wrap(defs, body)


def svg_top_021(item: dict[str, Any]) -> str:
    """米白人物插画卫衣"""
    art = """
    <g transform="translate(150,148)">
      <rect x="-34" y="-34" width="68" height="68" rx="8" fill="#ffffff" stroke="#3c3832" stroke-width="1.8"/>
      <!-- 潮流色块艺术人物插画 -->
      <circle cx="-10" cy="-12" r="14" fill="#e8b84b" opacity="0.85"/>
      <circle cx="14" cy="8" r="15" fill="#4b7cc2" opacity="0.75"/>
      <circle cx="0" cy="-10" r="10" fill="none" stroke="#23201c" stroke-width="2.2"/>
      <path d="M-16,24 C-14,6 -6,2 2,2 C10,2 16,8 18,24" fill="none" stroke="#23201c" stroke-width="2.2" stroke-linecap="round"/>
      <path d="M-4,-11 L-1,-11 M4,-11 L7,-11 M-1,-5 Q2,-3 5,-5" stroke="#23201c" stroke-width="1.8" stroke-linecap="round"/>
      <path d="M-24,22 L24,22" stroke="#d46348" stroke-width="2.4" stroke-linecap="round"/>
    </g>
    """
    return render_long_sleeve_top(item, is_sweatshirt=True, chest_art=art)


def svg_top_022(item: dict[str, Any]) -> str:
    """花灰无袖连帽卫衣（合身）"""
    pal = get_palette(item["color"])
    defs = base_fabric_grad(pal) + heather_pattern("heather022")
    vest_path = (
        "M116,52 L84,62 C88,92 86,120 76,144 L80,256 C80,262 84,265 90,265 "
        "L210,265 C216,265 220,262 220,256 L224,144 C214,120 212,92 216,62 "
        "L184,52 C172,68 128,68 116,52 Z"
    )
    body = f"""
    <!-- 连帽 -->
    <path d="M112,54 C108,24 126,14 150,14 C174,14 192,24 188,54 Z"
          fill="{pal['shade']}" stroke="{pal['stroke']}" stroke-width="2.3" stroke-linejoin="round"/>
    <path d="M124,50 C126,28 136,23 150,23 C164,23 174,28 176,50"
          fill="#8c929c" stroke="{pal['stroke']}" stroke-width="1.6"/>
    <!-- 无袖坎肩主体 -->
    <path d="{vest_path}" fill="url(#fabGrad)" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    <path d="{vest_path}" fill="url(#heather022)"/>
    <!-- 袖窿罗纹滚边 -->
    <path d="M84,62 C88,92 86,120 76,144" stroke="{pal['stroke']}" stroke-width="3.2" stroke-linecap="round" opacity="0.5"/>
    <path d="M216,62 C212,92 214,120 224,144" stroke="{pal['stroke']}" stroke-width="3.2" stroke-linecap="round" opacity="0.5"/>
    <!-- 抽绳 + 袋鼠袋 + 螺纹下摆 -->
    <path d="M138,62 L135,104 M162,62 L165,104" stroke="#2f353f" stroke-width="2.2" stroke-linecap="round"/>
    <path d="M108,180 L192,180 L200,236 L100,236 Z"
          fill="{pal['shade']}" opacity="0.55" stroke="{pal['stroke']}" stroke-width="1.9" stroke-linejoin="round"/>
    <rect x="80" y="246" width="140" height="19" rx="4" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="2"/>
    """
    return svg_wrap(defs, body)


def svg_top_023(item: dict[str, Any]) -> str:
    """白色MENTAL POWERS长袖T恤"""
    art = """
    <g transform="translate(150,136)" text-anchor="middle">
      <text x="0" y="-6" font-family="Arial, Helvetica, DejaVu Sans, sans-serif" font-size="16" font-weight="900" letter-spacing="2" fill="#181c22">MENTAL</text>
      <text x="0" y="14" font-family="Arial, Helvetica, DejaVu Sans, sans-serif" font-size="16" font-weight="900" letter-spacing="2" fill="#181c22">POWERS</text>
      <rect x="-34" y="21" width="68" height="3" rx="1.5" fill="#181c22"/>
    </g>
    """
    return render_long_sleeve_top(item, is_sweatshirt=False, chest_art=art)


def svg_top_024(item: dict[str, Any]) -> str:
    """紫色Nike圆领卫衣"""
    swoosh = mini_swoosh(170, 104, 1.05, "#ffffff")
    return render_long_sleeve_top(item, is_sweatshirt=True, chest_art=swoosh)


def svg_top_025(item: dict[str, Any]) -> str:
    """深藏蓝向日葵短袖T恤"""
    sunflower = """
    <g transform="translate(150,148)">
      <!-- 花茎与绿叶 -->
      <path d="M0,12 L0,46" stroke="#629864" stroke-width="3.2" stroke-linecap="round"/>
      <path d="M0,30 C-14,24 -18,32 -6,38 Z" fill="#629864"/>
      <path d="M0,26 C14,20 18,28 6,34 Z" fill="#77b079"/>
      <!-- 向日葵金色花瓣 -->
      <g fill="#f6c744" stroke="#d9931e" stroke-width="0.9">
        <ellipse cx="0" cy="-22" rx="5.5" ry="12"/>
        <ellipse cx="0" cy="14" rx="5.5" ry="12"/>
        <ellipse cx="-18" cy="-4" rx="12" ry="5.5"/>
        <ellipse cx="18" cy="-4" rx="12" ry="5.5"/>
        <ellipse cx="-13" cy="-17" rx="5.5" ry="11" transform="rotate(-45 -13 -17)"/>
        <ellipse cx="13" cy="-17" rx="5.5" ry="11" transform="rotate(45 13 -17)"/>
        <ellipse cx="-13" cy="9" rx="5.5" ry="11" transform="rotate(45 -13 9)"/>
        <ellipse cx="13" cy="9" rx="5.5" ry="11" transform="rotate(-45 13 9)"/>
      </g>
      <!-- 深棕花蕊 -->
      <circle cx="0" cy="-4" r="11" fill="#4f331d" stroke="#2c1a0d" stroke-width="1.5"/>
      <circle cx="-3" cy="-6" r="1.3" fill="#c79557"/>
      <circle cx="3" cy="-6" r="1.3" fill="#c79557"/>
      <circle cx="0" cy="-1" r="1.3" fill="#c79557"/>
      <circle cx="-4" cy="0" r="1.1" fill="#c79557"/>
      <circle cx="4" cy="0" r="1.1" fill="#c79557"/>
    </g>
    """
    return render_short_tee(item, chest_art=sunflower, drop_shoulder=True)


def svg_top_026(item: dict[str, Any]) -> str:
    """深藏蓝棕榈印花T恤"""
    palm = """
    <g transform="translate(150,148)">
      <!-- 落日圆盘 -->
      <circle cx="0" cy="-8" r="26" fill="#ef7e51" opacity="0.9"/>
      <line x1="-26" y1="6" x2="26" y2="6" stroke="#1e2e4a" stroke-width="2.6"/>
      <line x1="-22" y1="13" x2="22" y2="13" stroke="#1e2e4a" stroke-width="2.6"/>
      <!-- 棕榈树干与椰叶 -->
      <path d="M-8,34 C-6,12 -10,-2 -14,-14" stroke="#4eb89a" stroke-width="4" stroke-linecap="round"/>
      <path d="M12,34 C10,16 14,4 16,-8" stroke="#7dd3ba" stroke-width="3.4" stroke-linecap="round"/>
      <g stroke="#4eb89a" stroke-width="3" stroke-linecap="round">
        <path d="M-14,-14 Q-28,-22 -34,-12"/>
        <path d="M-14,-14 Q-24,-30 -12,-34"/>
        <path d="M-14,-14 Q0,-26 8,-16"/>
        <path d="M-14,-14 Q-26,-8 -28,2"/>
      </g>
      <g stroke="#7dd3ba" stroke-width="2.6" stroke-linecap="round">
        <path d="M16,-8 Q28,-18 34,-8"/>
        <path d="M16,-8 Q22,-24 12,-28"/>
        <path d="M16,-8 Q4,-18 -2,-8"/>
      </g>
    </g>
    """
    return render_short_tee(item, chest_art=palm, drop_shoulder=True)


# ==============================================================================
# 3. 裤子类（短裤 / 束脚卫裤 / 直筒卫裤 / 渐变卫裤）
# ==============================================================================

def render_shorts(
    item: dict[str, Any],
    extra_defs: str = "",
    overlay: str = "",
    drawstring_svg: str | None = None,
    denim: bool = False,
    heather: bool = False,
    sport_trim: bool = False,
) -> str:
    pal = get_palette(item["color"])
    shorts_path = (
        "M74,56 L226,56 L246,232 C246,237 242,240 236,240 L166,240 "
        "C161,240 158,236 156,230 L150,158 L144,230 C142,236 139,240 134,240 "
        "L64,240 C58,240 54,237 54,232 Z"
    )
    defs = base_fabric_grad(pal) + extra_defs
    if heather:
        defs += heather_pattern("heatherShorts")
    if denim:
        defs += denim_twill_pattern("denimShorts")

    tex_layer = ""
    if heather:
        tex_layer = f'<path d="{shorts_path}" fill="url(#heatherShorts)"/>'
    elif denim:
        tex_layer = f'<path d="{shorts_path}" fill="url(#denimShorts)"/>'

    if drawstring_svg is None:
        cord_color = "#f8fafc" if item["color"] in ("深蓝", "藏蓝", "花灰", "黑") else "#cfc6b4"
        drawstring_svg = f"""
        <path d="M144,72 C141,90 137,104 139,118" stroke="{cord_color}" stroke-width="3" stroke-linecap="round"/>
        <path d="M156,72 C159,90 163,104 161,118" stroke="{cord_color}" stroke-width="3" stroke-linecap="round"/>
        <path d="M144,72 C141,90 137,104 139,118" stroke="{pal['stroke']}" stroke-width="0.9" stroke-linecap="round"/>
        <path d="M156,72 C159,90 163,104 161,118" stroke="{pal['stroke']}" stroke-width="0.9" stroke-linecap="round"/>
        """

    stitch_color = "#D7A05B" if denim else pal["stroke"]
    stitch_op = "0.85" if denim else "0.35"

    trim_svg = ""
    if sport_trim:
        trim_svg = """
        <path d="M72,82 L56,228" stroke="#ffffff" stroke-width="3.2" stroke-linecap="round" opacity="0.85"/>
        <path d="M228,82 L244,228" stroke="#ffffff" stroke-width="3.2" stroke-linecap="round" opacity="0.85"/>
        """

    body = f"""
    <path d="{shorts_path}" fill="url(#fabGrad)" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    {tex_layer}
    {overlay}
    <!-- 松紧腰头 -->
    <rect x="74" y="56" width="152" height="24" rx="4" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="2.2"/>
    <line x1="76" y1="68" x2="224" y2="68" stroke="{pal['stroke']}" stroke-width="1" stroke-dasharray="4,4" opacity="0.4"/>
    <!-- 侧口袋弧线 + 门襟线 -->
    <path d="M74,90 C88,108 92,130 88,148" stroke="{stitch_color}" stroke-width="1.6" stroke-dasharray="3,2.5" opacity="{stitch_op}"/>
    <path d="M226,90 C212,108 208,130 212,148" stroke="{stitch_color}" stroke-width="1.6" stroke-dasharray="3,2.5" opacity="{stitch_op}"/>
    <path d="M150,82 L150,158" stroke="{pal['stroke']}" stroke-width="1.6" opacity="0.5"/>
    <!-- 裤脚车线 -->
    <line x1="56" y1="229" x2="142" y2="229" stroke="{stitch_color}" stroke-width="1.4" stroke-dasharray="3.5,2.5" opacity="{stitch_op}"/>
    <line x1="158" y1="229" x2="244" y2="229" stroke="{stitch_color}" stroke-width="1.4" stroke-dasharray="3.5,2.5" opacity="{stitch_op}"/>
    {trim_svg}
    {drawstring_svg}
    """
    return svg_wrap(defs, body)


def render_long_pants(
    item: dict[str, Any],
    tapered: bool = True,
    heather: bool = False,
    light_heather: bool = False,
    custom_grad: str | None = None,
    leg_art: str = "",
) -> str:
    pal = get_palette(item["color"])
    if tapered:
        # 束脚卫裤：大腿微宽、脚踝收口
        pants_path = (
            "M86,32 L214,32 L226,118 L212,254 L176,254 L154,122 "
            "L146,122 L124,254 L88,254 L74,118 Z"
        )
        cuffs = f"""
        <rect x="88" y="252" width="36" height="18" rx="4" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="2.2"/>
        <rect x="176" y="252" width="36" height="18" rx="4" fill="{pal['rib']}" stroke="{pal['stroke']}" stroke-width="2.2"/>
        """
    else:
        # 宽松直筒卫裤：垂直宽阔开放裤脚
        pants_path = (
            "M84,32 L216,32 L232,268 C232,272 228,274 222,274 L166,274 "
            "C161,274 158,271 158,266 L150,122 L142,266 C142,271 139,274 134,274 "
            "L78,274 C72,274 68,272 68,268 Z"
        )
        cuffs = f"""
        <line x1="70" y1="264" x2="140" y2="264" stroke="{pal['stroke']}" stroke-width="1.3" stroke-dasharray="3.5,2.5" opacity="0.4"/>
        <line x1="160" y1="264" x2="230" y2="264" stroke="{pal['stroke']}" stroke-width="1.3" stroke-dasharray="3.5,2.5" opacity="0.4"/>
        """

    defs = custom_grad if custom_grad else base_fabric_grad(pal)
    tex_layer = ""
    if heather:
        defs += heather_pattern("heatherPants", light=light_heather)
        tex_layer = f'<path d="{pants_path}" fill="url(#heatherPants)"/>'

    cord_color = "#e2e8f0" if item["color"] == "黑" else "#f8fafc"
    waist_fill = pal["rib"] if not custom_grad else "#f2f5f9"

    body = f"""
    <path d="{pants_path}" fill="url(#fabGrad)" stroke="{pal['stroke']}" stroke-width="2.4" stroke-linejoin="round"/>
    {tex_layer}
    <!-- 松紧腰头 -->
    <rect x="84" y="32" width="132" height="22" rx="4" fill="{waist_fill}" stroke="{pal['stroke']}" stroke-width="2.2"/>
    <line x1="88" y1="43" x2="212" y2="43" stroke="{pal['stroke']}" stroke-width="1" stroke-dasharray="4,4" opacity="0.4"/>
    <!-- 侧口袋与中缝线 -->
    <path d="M84,64 C96,80 100,100 96,118" stroke="{pal['stroke']}" stroke-width="1.6" opacity="0.45"/>
    <path d="M216,64 C204,80 200,100 204,118" stroke="{pal['stroke']}" stroke-width="1.6" opacity="0.45"/>
    <path d="M150,55 L150,122" stroke="{pal['stroke']}" stroke-width="1.6" opacity="0.5"/>
    <!-- 裤腿自然垂感高光 -->
    <path d="M104,118 L102,238" stroke="#ffffff" stroke-width="2.6" stroke-linecap="round" opacity="0.16"/>
    <path d="M196,118 L198,238" stroke="#ffffff" stroke-width="2.6" stroke-linecap="round" opacity="0.16"/>
    {cuffs}
    <!-- 抽绳 -->
    <path d="M144,46 C141,64 138,78 140,90" stroke="{cord_color}" stroke-width="2.8" stroke-linecap="round"/>
    <path d="M156,46 C159,64 162,78 160,90" stroke="{cord_color}" stroke-width="2.8" stroke-linecap="round"/>
    <path d="M144,46 C141,64 138,78 140,90" stroke="{pal['stroke']}" stroke-width="0.9" stroke-linecap="round"/>
    <path d="M156,46 C159,64 162,78 160,90" stroke="{pal['stroke']}" stroke-width="0.9" stroke-linecap="round"/>
    {leg_art}
    """
    return svg_wrap(defs, body)


def svg_bottom_001(item: dict[str, Any]) -> str:
    """花灰字母满印短裤"""
    shorts_path = (
        "M74,56 L226,56 L246,232 C246,237 242,240 236,240 L166,240 "
        "C161,240 158,236 156,230 L150,158 L144,230 C142,236 139,240 134,240 "
        "L64,240 C58,240 54,237 54,232 Z"
    )
    extra_defs = f"""
    <clipPath id="clipB001"><path d="{shorts_path}"/></clipPath>
    <pattern id="alloverLetters" width="44" height="36" patternUnits="userSpaceOnUse" patternTransform="rotate(-12)">
      <text x="4" y="14" font-family="Arial, DejaVu Sans, sans-serif" font-size="10" font-weight="800" fill="#2f353f" opacity="0.28">A · N</text>
      <text x="20" y="30" font-family="Arial, DejaVu Sans, sans-serif" font-size="9.5" font-weight="800" fill="#2f353f" opacity="0.24">S · X</text>
    </pattern>"""
    overlay = '<rect x="50" y="78" width="200" height="166" fill="url(#alloverLetters)" clip-path="url(#clipB001)"/>'
    return render_shorts(item, extra_defs=extra_defs, overlay=overlay, heather=True)


def svg_bottom_002(item: dict[str, Any]) -> str:
    """浅花灰Nike束脚卫裤"""
    return render_long_pants(
        item,
        tapered=True,
        heather=True,
        light_heather=True,
        leg_art=mini_swoosh(182, 108, 0.9, "#242932"),
    )


def svg_bottom_003(item: dict[str, Any]) -> str:
    """藏蓝运动短裤"""
    return render_shorts(item, sport_trim=True)


def svg_bottom_004(item: dict[str, Any]) -> str:
    """深蓝牛仔抽绳短裤"""
    return render_shorts(item, denim=True)


def svg_bottom_005(item: dict[str, Any]) -> str:
    """浅花灰薄款直筒卫裤"""
    return render_long_pants(item, tapered=False, heather=True, light_heather=True)


def svg_bottom_006(item: dict[str, Any]) -> str:
    """米白针织抽绳短裤"""
    return render_shorts(item)


def svg_bottom_007(item: dict[str, Any]) -> str:
    """黑色Nike束脚卫裤"""
    return render_long_pants(
        item,
        tapered=True,
        leg_art=mini_swoosh(182, 108, 0.9, "#f8fafc"),
    )


def svg_bottom_008(item: dict[str, Any]) -> str:
    """白色彩虹抽绳短裤"""
    extra_defs = """
    <linearGradient id="rainbowGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#ef4444"/>
      <stop offset="25%" stop-color="#f59e0b"/>
      <stop offset="50%" stop-color="#22c55e"/>
      <stop offset="75%" stop-color="#3b82f6"/>
      <stop offset="100%" stop-color="#a855f7"/>
    </linearGradient>"""
    rainbow_cord = """
    <path d="M144,72 C141,92 137,108 139,124" stroke="url(#rainbowGrad)" stroke-width="4.2" stroke-linecap="round"/>
    <path d="M156,72 C159,92 163,108 161,124" stroke="url(#rainbowGrad)" stroke-width="4.2" stroke-linecap="round"/>
    <rect x="196" y="216" width="24" height="4.5" rx="2" fill="url(#rainbowGrad)"/>
    """
    return render_shorts(item, extra_defs=extra_defs, drawstring_svg=rainbow_cord)


def svg_bottom_009(item: dict[str, Any]) -> str:
    """花灰Nike针织短裤"""
    return render_shorts(
        item,
        heather=True,
        overlay=mini_swoosh(194, 198, 0.95, "#1f242c"),
    )


def svg_bottom_010(item: dict[str, Any]) -> str:
    """黑色Nike火焰标卫裤"""
    flame_badge = f"""
    <!-- 左腿潮流火焰标 + Swoosh -->
    <g transform="translate(182,102)">
      <path d="M14,22 C4,22 0,14 4,6 C6,10 9,9 10,3 C12,-4 19,-6 18,2 C22,-2 28,2 25,11 C24,18 20,22 14,22 Z"
            fill="#f97316" stroke="#dc2626" stroke-width="1.2"/>
      <path d="M14,20 C8,20 7,14 10,9 C12,12 14,10 15,6 C19,9 21,14 18,18 C17,20 16,20 14,20 Z"
            fill="#facc15"/>
      {mini_swoosh(2, 12, 0.85, "#ffffff")}
    </g>
    """
    return render_long_pants(item, tapered=True, leg_art=flame_badge)


def svg_bottom_011(item: dict[str, Any]) -> str:
    """白灰渐变抽绳卫裤"""
    ombre_grad = """
    <linearGradient id="fabGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#FFFFFF"/>
      <stop offset="32%" stop-color="#ECEFF4"/>
      <stop offset="68%" stop-color="#BFC6D0"/>
      <stop offset="100%" stop-color="#7F8794"/>
    </linearGradient>"""
    return render_long_pants(item, tapered=False, custom_grad=ombre_grad)


RENDERERS = {
    "outer_001": svg_outer_001,
    "outer_002": svg_outer_002,
    "outer_003": svg_outer_003,
    "outer_004": svg_outer_004,
    "outer_005": svg_outer_005,
    "outer_006": svg_outer_006,
    "top_001": svg_top_001,
    "top_002": svg_top_002,
    "top_003": svg_top_003,
    "top_005": svg_top_005,
    "top_006": svg_top_006,
    "top_007": svg_top_007,
    "top_008": svg_top_008,
    "top_009": svg_top_009,
    "top_010": svg_top_010,
    "top_011": svg_top_011,
    "top_015": svg_top_015,
    "top_016": svg_top_016,
    "top_017": svg_top_017,
    "top_018": svg_top_018,
    "top_020": svg_top_020,
    "top_021": svg_top_021,
    "top_022": svg_top_022,
    "top_023": svg_top_023,
    "top_024": svg_top_024,
    "top_025": svg_top_025,
    "top_026": svg_top_026,
    "bottom_001": svg_bottom_001,
    "bottom_002": svg_bottom_002,
    "bottom_003": svg_bottom_003,
    "bottom_004": svg_bottom_004,
    "bottom_005": svg_bottom_005,
    "bottom_006": svg_bottom_006,
    "bottom_007": svg_bottom_007,
    "bottom_008": svg_bottom_008,
    "bottom_009": svg_bottom_009,
    "bottom_010": svg_bottom_010,
    "bottom_011": svg_bottom_011,
}


def fallback_render(item: dict[str, Any]) -> str:
    """为未来新增单品提供兜底渲染。"""
    cat = item.get("category", "")
    name = item.get("name", "")
    if cat == "裤子":
        if "短裤" in name:
            return render_shorts(item)
        return render_long_pants(item, tapered="束脚" in name)
    if "卫衣" in name:
        return render_long_sleeve_top(item, is_sweatshirt=True)
    if "长袖" in name or cat == "外套":
        return render_long_sleeve_top(item, is_sweatshirt=False)
    return render_short_tee(item, drop_shoulder=item.get("fit") == "宽松")


def main() -> None:
    setup_stdio()
    data = json.loads(WARDROBE_PATH.read_text(encoding="utf-8"))
    items = data.get("items", [])
    SVG_DIR.mkdir(parents=True, exist_ok=True)

    count = 0
    for item in items:
        item_id = item["id"]
        renderer = RENDERERS.get(item_id, fallback_render)
        svg_text = renderer(item)
        out_path = SVG_DIR / f"{item_id}.svg"
        out_path.write_text(svg_text, encoding="utf-8")
        count += 1

    print(f"已为 {count} 件单品生成专属 SVG 矢量图 -> {SVG_DIR}")


if __name__ == "__main__":
    main()
