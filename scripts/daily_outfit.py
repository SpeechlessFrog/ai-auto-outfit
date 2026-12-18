# -*- coding: utf-8 -*-
"""每日天气穿搭推荐、矢量图拼图合成与微信（PushPlus）自动推送脚本。

流程：
1. 加载本地 .env 或云端环境变量（兼容 HTTP_PROXY / HTTPS_PROXY、GEMINI_MODEL 与 OUTFIT_IMAGE_URL）
2. 调用 Open-Meteo API 获取厦门翔安区当天预报
3. 读取 data/wardrobe.json 可用单品与 data/history.json 近 7 天穿搭记录，计算连穿天数与洗衣冷却期
4. 调用 Gemini API（默认 gemini-4-helium，失败自动降级至 gemini-4-hydrogen / gemini-3.8-flash 等）生成严格 JSON 穿搭方案
5. 从 assets/svgs/ 读取 Plan A 单品矢量图，合成为手账风拼图保存至 output/today_outfit.png
6. 渲染移动端适配 HTML 卡片（若配置 OUTFIT_IMAGE_URL 则嵌入拼图）并通过 PushPlus 推送到微信
7. 将今日 Plan A 单品 ID 写入 data/history.json（仅保留近 14 天）
"""

from __future__ import annotations

import argparse
import html
import io
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
import resvg_py
from dotenv import load_dotenv
from google import genai
from google.genai import types
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
WARDROBE_PATH = ROOT_DIR / "data" / "wardrobe.json"
HISTORY_PATH = ROOT_DIR / "data" / "history.json"
SVG_DIR = ROOT_DIR / "assets" / "svgs"
OUTPUT_IMAGE_PATH = ROOT_DIR / "output" / "today_outfit.png"
PUSH_PAYLOAD_PATH = ROOT_DIR / ".tmp_push_payload.json"

LOCATION_NAME = "厦门翔安"
LATITUDE = 24.62
LONGITUDE = 118.25
TIMEZONE_NAME = "Asia/Shanghai"
CST = timezone(timedelta(hours=8))

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
PUSHPLUS_URL = "https://www.pushplus.plus/send"
DEFAULT_GEMINI_MODEL = "gemini-4-helium"
FALLBACK_GEMINI_MODELS = (
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
)
GEMINI_HTTP_TIMEOUT_MS = 90_000
GEMINI_THINKING_BUDGET = 1024
GEMINI_MAX_ROUNDS = 2
GEMINI_ROUND_BACKOFF_SECONDS = 20
LOCAL_FALLBACK_MODEL_TAG = "local-rule-fallback"
LOCAL_FALLBACK_NOTICE = "今日 Gemini 接口高负载，已自动启用本地规则兜底搭配"

TARGET_SLOTS = (
    ("08:00", "08:00 早"),
    ("13:00", "13:00 午"),
    ("20:00", "20:00 晚"),
)
WEEKDAYS_CN = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
HISTORY_LOOKBACK_DAYS = 7
HISTORY_RETENTION_DAYS = 14
LAUNDRY_COOLDOWN_DAYS = 3
MID_BOTTOM_MAX_STREAK = 3
OUTER_MAX_STREAK = 5

LAYER_ORDER = {
    "外层": 0,
    "中层": 1,
    "内搭": 2,
    "下装": 3,
    "鞋子": 4,
    "配饰": 5,
}

LAYER_BADGE_STYLES = {
    "外层": ("#1e293b", "#ffffff"),
    "中层": ("#475569", "#ffffff"),
    "内搭": ("#e2e8f0", "#334155"),
    "下装": ("#dbeafe", "#1d4ed8"),
    "鞋子": ("#fef3c7", "#92400e"),
    "配饰": ("#f3e8ff", "#6b21a8"),
}

# 颜色名称 -> 色卡色值（支持单色或双色拼接色卡）
COLOR_SWATCH_MAP: dict[str, tuple[str, ...]] = {
    "黄绿": ("#D7F338",),
    "米白": ("#F3EDE2",),
    "奶白": ("#FAF5E8",),
    "白": ("#FFFFFF",),
    "深蓝": ("#2F4E78",),
    "浅蓝白条纹": ("#8BC0EA", "#FAFDFF"),
    "花灰": ("#B5BAC2",),
    "浅花灰": ("#D3D8DF",),
    "绿蓝格纹": ("#2E6B53", "#1E3A5F"),
    "军绿": ("#5C6849",),
    "浅蓝": ("#9BC4E8",),
    "灰紫": ("#9C8EA9", "#6E5C82"),
    "芥末绿": ("#B7AA4B",),
    "雾蓝": ("#7797B5",),
    "炭灰": ("#444A52",),
    "深灰": ("#585E67",),
    "紫色": ("#74569C",),
    "深藏蓝": ("#1E2E4A",),
    "藏蓝": ("#23395D",),
    "黑": ("#22272E",),
    "白灰渐变": ("#F8FAFC", "#8A929C"),
}

WMO_WEATHER_MAP = {
    0: "晴",
    1: "大部晴朗",
    2: "多云",
    3: "阴",
    45: "有雾",
    48: "雾凇",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "浓毛毛雨",
    56: "冻毛毛雨",
    57: "强冻毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "小冻雨",
    67: "强冻雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "米雪",
    80: "小阵雨",
    81: "阵雨",
    82: "强阵雨",
    85: "小阵雪",
    86: "强阵雪",
    95: "雷阵雨",
    96: "雷阵雨伴小冰雹",
    99: "雷阵雨伴冰雹",
}

OUTFIT_SYSTEM_PROMPT = """你是一位精通男装 Clean Fit、轻复古街头与都市机能风格的私人造型师，同时深谙福建厦门翔安区海风大、早晚温差显著的气候特点。
你的任务是根据【今日翔安分时段天气】、【用户衣橱清单】和【近 7 天穿着记录】，为用户挑选今日最帅、得体且舒适的 2 套搭配方案（Plan A 主推 + Plan B 备选）。

### 一、穿搭对象档案
- 体型特征：男，183cm / 75kg，身材匀称高挑，驾驭微宽松、直筒、叠穿廓形极具优势；切忌全身过于松垮无精神或上下同色睡衣感。
- 体质偏好：**明显怕热易出汗**，厦门白天日照体感偏高。
- 常用场景：大学校园日常上课、图书馆、逛街出行，追求“看似轻松随性、实则干净利落有品位”的少年感与质感。
- 风格方向：以 Clean Fit 干净清爽为主基调，根据天气灵活切换【阳光清爽学院】、【美式轻复古叠穿】、【都市机能休闲】三种氛围。

### 二、严格选品与气候适配（最高优先级红线）
1. **绝对忠实衣橱**：只能从提供的 wardrobe.json（available=true）中选择单品，严禁编造不存在的衣物。
2. **怕热体感温度偏置（+3℃ ~ +5℃，温度舒适度永远高于叠穿造型）**：
   - 匹配单品 temp_range 时，**必须**自动将预报气温上调 +3℃ ~ +5℃ 作为真实体感参考（例如预报 16~23℃ 按 20~27℃ 选衣；预报 19~28℃ 按 23~32℃ 的盛夏体感选衣）。
   - **绝不允许为了凑“美式叠穿/材质碰撞”而在温暖或偏热天气硬塞长袖牛仔衬衫、卫衣或厚长裤！**
   - **偏热/夏感天气（白天最高温 >= 25℃ 且早晚 >= 18℃，或全天最高温 >= 27℃，对应体感 >= 29℃）**：
     * **严禁**推荐长袖牛仔衬衫、长袖 T 恤、任何卫衣或任何长卫裤。
     * 上装优先【单穿短袖 T 恤 / Polo 衫】，或【短袖 T 恤 + 短袖薄衬衫（浅蓝条纹/绿蓝格纹短袖衬衫）/ 超薄防晒衣】；下装优先选【短裤】（牛仔短裤、针织短裤、运动短裤等），切忌穿长裤闷汗。
   - **温暖天气（白天最高温 18~24℃，对应体感 22~28℃）**：
     * 内搭一律优先选【短袖 T 恤】，**严禁**推荐中层卫衣（圆领/连帽卫衣）、长袖打底 T 恤、加绒外套、米白厚夹克与偏厚束脚卫裤（十几二十度绝不穿厚卫衣/厚夹克）。
     * 仅在早晚确实偏凉（最低温 < 18℃）时，才在短袖 T 外搭方便随时脱卸的薄衬衫/薄外套；下装在 15℃ 以上优先选薄款直筒长裤，白天 >= 22℃ 时可直接配短裤。
   - **微凉与明显降温天气**：
     * 14~17℃ 优先薄卫衣或 T 恤 + 薄外套 + 薄款直筒长裤，仍不启用厚夹克/加绒外套。
     * 偏厚的束脚卫裤、加绒拉链外套、米白机能厚夹克**仅在明显降温（全天最高温 < 14℃ 或早晚 < 10℃ 且大风）时才允许启用**。
   - **温差与风雨判定**：仅当早晚最低温 < 18℃ 且温差 >= 6℃ 时才优先“短袖内搭 + 长袖可脱卸外套”叠穿（若早晚已 >= 18℃ 则无需长袖外套）；风大（>= 20 km/h）或降水概率 >= 30% 时优先选符合当前温度的防风单品并在贴士里提醒带伞。

### 三、穿着周期与洗衣冷却规则（结合近 7 天 history.json）
- **每日必换（穿 1 天即洗，换下后进入 3 天洗衣冷却期，严禁连续两天推荐）**：
  * 所有短袖上衣（短袖 T 恤、Polo 衫）
  * 所有长袖上衣（长袖 T 恤、长袖打底衫、贴身/单穿的长袖衬衫）
  * 所有短裤（牛仔短裤、针织短裤、运动短裤等）
- **允许连穿 2~3 天（换下后进入 3 天洗衣冷却期）**：
  * 仅限【长裤】（卫裤、休闲长裤等）以及【内搭了打底 T 恤的套头卫衣】。温度和风格合适时可优先建议“续穿昨日”（在理由中自然注明“续穿昨日”），只更换每日必换的内搭或短裤；连穿满 2~3 天或因温差换下后，进入 3 天洗衣冷却期。
- **允许连穿 4~5 天**：
  * 各类【外套】（夹克、防晒衣、敞开当外套叠穿的牛仔/条纹/格纹衬衫等），只要符合当天温度和防风需求即可继续沿用，不强行每日更换。

### 四、核心审美法则（决定“帅不帅”的关键）
1. **三色封顶与 60-30-10 配色法则**：
   - 全身主色严格不超过 3 种（黑、白、米白、灰、深藏蓝、牛仔蓝属于百搭中性色）。
   - 善用低饱和中间色（雾蓝、炭灰、深灰、奶白、军绿、浅蓝）打造高级耐看的 Clean Fit 质感，避免生硬死板的纯黑配高饱和荧光色。
   - 明暗对比：优先“上浅下深”或“上深下浅”；外套敞开穿时，内搭必须与外套拉开清晰色差（偏热天可用浅蓝条纹/绿蓝格纹短袖衬衫配纯白 T，偏凉天再用深蓝牛仔衬衫配奶白 T，降温天再用米白夹克配深色内搭）。
2. **严禁“睡衣套装感”与材质碰撞**：
   - 绝对禁止把同色系或相近色的针织卫衣与针织卫裤搭成一身（尤其是花灰/浅花灰卫衣配浅花灰卫裤）。
   - 在符合当日温度的前提下优先制造【硬挺梭织 × 柔软针织】的材质层次（如偏热天用短袖衬衫/棉T + 牛仔短裤，微凉天用薄衬衫 + 薄卫裤，降温天再用夹克/卫衣），绝不为了叠穿牺牲清爽度。
3. **唯一视觉主角（繁简平衡 + 亮色孤立）**：
   - 全身最多只允许 1 件“视觉主角”单品：包括大面积印花（如向日葵、大树、人物插画、灰紫扎染）、满印下装（如花灰字母满印短裤）、明显格纹/条纹，或高饱和亮色（荧光黄绿防晒衣、紫色卫衣、芥末绿 T）。
   - 主角之外的其余单品必须选用纯色、素面或极简小标款来压住画面；若条件允许，可让下装或鞋子颜色呼应印花/条纹里的某一种颜色。
4. **版型比例与穿法细节（在搭配理由中给出具体动作）**：
   - 避免“全身五五分”或邋遢感：在搭配亮点中顺手给出 1 个可立刻照做的穿法微调，例如“宽松短袖 T 轻塞前摆/微卷袖口显利落”、“短袖衬衫敞开当外搭拉出纵向线条”、“偏凉天卫衣内搭白 T 露 2~3cm 下摆或薄衬衫挽袖至小臂”。
5. **三明治配鞋建议**：
   - 衣橱清单暂不含鞋子，请在每套方案的理由或贴士中，按【三明治法则】（鞋履颜色呼应上衣/内搭或外套颜色，与裤子形成区隔）给出 1 句具体的配鞋建议（如“配白灰复古跑鞋/小白鞋呼应内搭，或黑鞋压住裤脚”）。

### 五、双方案差异化要求
- **Plan A（今日最帅主推）**：综合天气、审美质感与续穿逻辑的最优解。
- **Plan B（备选方案）**：防止 Plan A 某件刚好在洗，尽量不与 Plan A 共用核心上衣/外套，并尽量切换另一种风格氛围（例如 A 偏清爽干净，B 偏复古街头）。"""


def setup_stdio() -> None:
    """确保 Windows 控制台输出中文不触发编码异常。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def load_environment(
    require_gemini: bool = True,
    require_pushplus: bool = True,
) -> tuple[str, str, str]:
    """加载 .env（本地）或读取云端环境变量，并清理空代理配置。"""
    load_dotenv(dotenv_path=ENV_PATH, override=False)

    # 清理空代理变量，并兼容误填为 Markdown 链接格式（如 [http://127.0.0.1:7892](http://127.0.0.1:7892)）的代理值
    for key in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        val = os.environ.get(key)
        if val is None:
            continue
        cleaned = val.strip()
        if not cleaned:
            os.environ.pop(key, None)
            continue
        md_link = re.fullmatch(r"\[[^\]]*\]\(([^)\s]+)\)", cleaned)
        if md_link:
            os.environ[key] = md_link.group(1)

    gemini_api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    pushplus_token = os.environ.get("PUSHPLUS_TOKEN", "").strip()
    outfit_image_url = os.environ.get("OUTFIT_IMAGE_URL", "").strip()

    missing = []
    if require_gemini and (
        not gemini_api_key or gemini_api_key == "your_gemini_api_key_here"
    ):
        missing.append("GEMINI_API_KEY")
    if require_pushplus and (
        not pushplus_token or pushplus_token == "your_pushplus_token_here"
    ):
        missing.append("PUSHPLUS_TOKEN")

    if missing:
        raise RuntimeError(
            f"缺少必要的环境变量：{', '.join(missing)}。请配置 .env 文件或 GitHub Secrets。"
        )

    return gemini_api_key, pushplus_token, outfit_image_url


def resolve_gemini_models() -> list[str]:
    """解析按优先级排序的 Gemini 候选模型列表（支持 GEMINI_MODEL 覆盖与自动降级）。"""
    env_model = os.environ.get("GEMINI_MODEL", "").strip()
    candidates: list[str] = []
    if env_model:
        candidates.append(env_model)
    candidates.append(DEFAULT_GEMINI_MODEL)
    candidates.extend(FALLBACK_GEMINI_MODELS)

    ordered: list[str] = []
    for model_name in candidates:
        normalized = model_name.removeprefix("models/").strip()
        if normalized and normalized not in ordered:
            ordered.append(normalized)
    return ordered


def fmt_num(value: float) -> str:
    """格式化浮点数，去除无意义的 .0。"""
    text = f"{float(value):.1f}"
    return text.rstrip("0").rstrip(".")


def describe_weather_code(code: Any) -> str:
    """将 Open-Meteo WMO 天气代码转为中文描述。"""
    if code is None:
        return "多云"
    try:
        return WMO_WEATHER_MAP.get(int(code), f"天气({code})")
    except (TypeError, ValueError):
        return "多云"


def kmh_to_beaufort(speed_kmh: float) -> int:
    """将风速（km/h）换算为蒲福风级。"""
    thresholds = (1, 6, 12, 20, 29, 39, 50, 62, 75, 89, 103, 118)
    for level, limit in enumerate(thresholds):
        if speed_kmh < limit:
            return level
    return 12


def fetch_weather() -> dict[str, Any]:
    """调用 Open-Meteo 获取厦门翔安区当天天气预报。"""
    params = {
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "timezone": TIMEZONE_NAME,
        "forecast_days": 1,
        "daily": ",".join(
            [
                "weather_code",
                "temperature_2m_max",
                "temperature_2m_min",
                "wind_speed_10m_max",
                "precipitation_probability_max",
            ]
        ),
        "hourly": ",".join(
            [
                "temperature_2m",
                "apparent_temperature",
                "precipitation_probability",
                "wind_speed_10m",
                "weather_code",
            ]
        ),
        "wind_speed_unit": "kmh",
    }

    resp = requests.get(OPEN_METEO_URL, params=params, timeout=20)
    resp.raise_for_status()
    payload = resp.json()

    daily = payload.get("daily", {})
    hourly = payload.get("hourly", {})

    daily_times = daily.get("time") or []
    today_str = (
        daily_times[0] if daily_times else datetime.now(CST).strftime("%Y-%m-%d")
    )
    today_date = date.fromisoformat(today_str)
    weekday_cn = WEEKDAYS_CN[today_date.weekday()]

    temp_max = round(float(daily["temperature_2m_max"][0]), 1)
    temp_min = round(float(daily["temperature_2m_min"][0]), 1)
    temp_diff = round(temp_max - temp_min, 1)

    raw_wind_max = (daily.get("wind_speed_10m_max") or [None])[0]
    if raw_wind_max is None:
        hourly_winds = [
            float(v) for v in (hourly.get("wind_speed_10m") or []) if v is not None
        ]
        raw_wind_max = max(hourly_winds) if hourly_winds else 0.0
    wind_speed_max = round(float(raw_wind_max), 1)
    wind_level = kmh_to_beaufort(wind_speed_max)

    raw_precip_max = (daily.get("precipitation_probability_max") or [None])[0]
    if raw_precip_max is None:
        hourly_precips = [
            float(v)
            for v in (hourly.get("precipitation_probability") or [])
            if v is not None
        ]
        raw_precip_max = max(hourly_precips) if hourly_precips else 0
    precip_prob_max = int(round(float(raw_precip_max)))

    weather_code = (daily.get("weather_code") or [None])[0]
    weather_desc = describe_weather_code(weather_code)

    hourly_times = hourly.get("time") or []
    hourly_temp = hourly.get("temperature_2m") or []
    hourly_apparent = hourly.get("apparent_temperature") or []
    hourly_precip = hourly.get("precipitation_probability") or []
    hourly_wind = hourly.get("wind_speed_10m") or []
    hourly_code = hourly.get("weather_code") or []

    time_index = {t: idx for idx, t in enumerate(hourly_times)}
    slots: list[dict[str, Any]] = []
    for hour_str, label in TARGET_SLOTS:
        target_key = f"{today_str}T{hour_str}"
        idx = time_index.get(target_key)
        if idx is None:
            idx = next(
                (i for i, t in enumerate(hourly_times) if t.endswith(f"T{hour_str}")),
                None,
            )
        if idx is None:
            raise RuntimeError(f"Open-Meteo 返回数据中缺少 {hour_str} 时段预报。")

        slot_temp = round(float(hourly_temp[idx]), 1)
        slot_apparent = round(float(hourly_apparent[idx]), 1)
        slot_precip = (
            int(round(float(hourly_precip[idx])))
            if idx < len(hourly_precip) and hourly_precip[idx] is not None
            else 0
        )
        slot_wind = (
            round(float(hourly_wind[idx]), 1)
            if idx < len(hourly_wind) and hourly_wind[idx] is not None
            else 0.0
        )
        slot_desc = (
            describe_weather_code(hourly_code[idx])
            if idx < len(hourly_code)
            else weather_desc
        )

        slots.append(
            {
                "time": hour_str,
                "label": label,
                "temp": slot_temp,
                "apparent_temp": slot_apparent,
                "precip_prob": slot_precip,
                "wind_speed": slot_wind,
                "weather_desc": slot_desc,
            }
        )

    return {
        "location": LOCATION_NAME,
        "date": today_str,
        "date_cn": f"{today_date.month}月{today_date.day}日",
        "weekday_cn": weekday_cn,
        "weather_desc": weather_desc,
        "temp_max": temp_max,
        "temp_min": temp_min,
        "temp_diff": temp_diff,
        "wind_speed_max": wind_speed_max,
        "wind_level": wind_level,
        "precip_prob_max": precip_prob_max,
        "slots": slots,
        "need_layering": temp_diff >= 6.0,
        "need_windproof_or_umbrella": wind_speed_max >= 20.0 or precip_prob_max >= 30,
    }


def load_wardrobe() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """读取衣橱并筛选 available 为 true 的单品。"""
    if not WARDROBE_PATH.exists():
        raise FileNotFoundError(f"未找到衣橱文件：{WARDROBE_PATH}")

    raw = json.loads(WARDROBE_PATH.read_text(encoding="utf-8"))
    items = [item for item in raw.get("items", []) if item.get("available") is True]
    if not items:
        raise ValueError("data/wardrobe.json 中没有 available=true 的可用单品。")

    items_by_id = {item["id"]: item for item in items}
    return items, items_by_id


def load_history() -> list[dict[str, Any]]:
    """读取历史穿搭记录（不存在或为空时返回空列表）。"""
    if not HISTORY_PATH.exists():
        return []
    content = HISTORY_PATH.read_text(encoding="utf-8").strip()
    if not content:
        return []
    data = json.loads(content)
    if not isinstance(data, list):
        raise ValueError("data/history.json 格式错误，应为 JSON 数组。")
    return data


def infer_item_layer(item_id: str, items_by_id: dict[str, dict[str, Any]]) -> str:
    """推断单品层级（内搭 / 中层 / 下装 / 外层）。"""
    item = items_by_id.get(item_id)
    if item is not None:
        layer = str(item.get("layer", "")).strip()
        if layer:
            return layer
        category = str(item.get("category", "")).strip()
        if category == "外套":
            return "外层"
        if category == "裤子":
            return "下装"
        if category == "上衣":
            return "内搭"
    if str(item_id).startswith("outer_"):
        return "外层"
    if str(item_id).startswith("bottom_"):
        return "下装"
    return "内搭"


def is_shorts_item(item: dict[str, Any] | None) -> bool:
    """判断单品是否为短裤（短裤属于每日必换，严禁连续两天推荐）。"""
    if not item:
        return False
    name = str(item.get("name", ""))
    return any(kw in name for kw in ("短裤", "五分裤", "七分裤", "中裤"))


def classify_wear_cycle(
    item_id: str,
    items_by_id: dict[str, dict[str, Any]],
    worn_day_ids: list[str] | None = None,
) -> tuple[str, str]:
    """根据单品细分类别返回穿着周期类型与中文标签。

    返回值 (cycle_type, cycle_label)：
    - ("daily", ...): 每日必换（短袖上衣、长袖上衣/打底、贴身/单穿衬衫、所有短裤），穿 1 天即入 3 天洗衣冷却期
    - ("mid_or_long_pants", ...): 允许连穿 2~3 天（仅限长裤、内搭打底 T 恤的套头卫衣）
    - ("outer", ...): 允许连穿 4~5 天（夹克、防晒衣、敞开当外套叠穿的牛仔/条纹/格纹衬衫等）
    """
    item = items_by_id.get(item_id)
    layer = infer_item_layer(item_id, items_by_id)
    category = str(item.get("category", "")).strip() if item else ""
    name = str(item.get("name", "")).strip() if item else ""

    if layer == "下装" or category == "裤子":
        if is_shorts_item(item):
            return "daily", "短裤"
        return "mid_or_long_pants", "长裤"

    if layer == "内搭":
        if "长袖" in name:
            return "daily", "长袖上衣"
        return "daily", "短袖上衣"

    if layer == "中层":
        if "卫衣" in name:
            return "mid_or_long_pants", "套头卫衣"
        return "daily", "长袖上衣"

    if layer == "外层" or category == "外套":
        # 衬衫若当天未搭配内搭 T 恤（属于贴身/单穿），按每日必换处理；敞开叠穿则按外套处理
        if "衬衫" in name and worn_day_ids is not None:
            has_inner_t = any(
                other_id != item_id and infer_item_layer(other_id, items_by_id) == "内搭"
                for other_id in worn_day_ids
            )
            if not has_inner_t:
                return "daily", "单穿衬衫"
        return "outer", "外套"

    return "daily", "贴身单品"


def analyze_wear_history(
    history: list[dict[str, Any]],
    today_str: str,
    items_by_id: dict[str, dict[str, Any]],
    days: int = HISTORY_LOOKBACK_DAYS,
) -> dict[str, Any]:
    """分析最近 N 天穿搭历史，按细分品类计算连穿天数、昨日续穿建议与 3 天洗衣冷却状态。"""
    today = date.fromisoformat(today_str)
    yesterday = today - timedelta(days=1)

    worn_by_date: dict[date, list[str]] = {}
    for entry in history:
        entry_date_str = str(entry.get("date", "")).strip()
        try:
            entry_date = date.fromisoformat(entry_date_str)
        except ValueError:
            continue
        if entry_date < today:
            worn_by_date[entry_date] = list(entry.get("item_ids") or [])

    recent_records: list[dict[str, Any]] = []
    worn_dates_in_window: dict[str, list[date]] = {}
    for offset in range(1, days + 1):
        d = today - timedelta(days=offset)
        item_ids = worn_by_date.get(d)
        if not item_ids:
            continue
        recent_records.append({"date": d.isoformat(), "days_ago": offset, "item_ids": item_ids})
        for iid in item_ids:
            worn_dates_in_window.setdefault(iid, []).append(d)

    blocked_items: list[dict[str, Any]] = []
    blocked_ids: set[str] = set()
    blocked_reasons: dict[str, str] = {}
    continue_yesterday_items: list[dict[str, Any]] = []
    continue_streak_map: dict[str, int] = {}
    outer_rotation_items: list[dict[str, Any]] = []

    for iid, dates_desc in worn_dates_in_window.items():
        dates_asc = sorted(set(dates_desc))
        last_worn = dates_asc[-1]
        days_since_last = (today - last_worn).days
        worn_yesterday = last_worn == yesterday
        layer = infer_item_layer(iid, items_by_id)
        item_name = items_by_id[iid]["name"] if iid in items_by_id else iid
        cycle_type, cycle_label = classify_wear_cycle(
            iid, items_by_id, worn_day_ids=worn_by_date.get(last_worn)
        )

        # 统计截止昨日的连续穿着天数（向前追踪超出 7 天的历史，防止外套连穿计数截断）
        streak = 0
        if worn_yesterday:
            cursor = yesterday
            while cursor in worn_by_date and iid in worn_by_date[cursor]:
                streak += 1
                cursor -= timedelta(days=1)

        if cycle_type == "daily":
            # 短裤、短袖上衣、长袖上衣、贴身/单穿衬衫：绝不标“可续穿昨日”，穿 1 天即进入 3 天洗衣冷却期
            if 1 <= days_since_last <= LAUNDRY_COOLDOWN_DAYS:
                blocked_ids.add(iid)
                if worn_yesterday:
                    reason = (
                        f"昨日穿过（{cycle_label}每日必换，严禁连续两天推荐），今日禁止推荐，"
                        f"进入 {LAUNDRY_COOLDOWN_DAYS} 天洗衣冷却（冷却第 1/{LAUNDRY_COOLDOWN_DAYS} 天）"
                    )
                else:
                    reason = (
                        f"{last_worn.isoformat()} 穿过已换下（{cycle_label}每日必换），处于 {LAUNDRY_COOLDOWN_DAYS} 天洗衣冷却期"
                        f"（冷却第 {days_since_last}/{LAUNDRY_COOLDOWN_DAYS} 天），今日禁止推荐"
                    )
                blocked_reasons[iid] = reason
                blocked_items.append(
                    {"id": iid, "name": item_name, "layer": layer, "reason": reason}
                )

        elif cycle_type == "mid_or_long_pants":
            # 仅限长裤与内搭了打底 T 恤的套头卫衣：允许连穿 2~3 天，换下后进入 3 天洗衣冷却期
            if worn_yesterday:
                if streak >= MID_BOTTOM_MAX_STREAK:
                    blocked_ids.add(iid)
                    reason = (
                        f"已连续穿着满 {streak} 天，今日必须换下并进入 "
                        f"{LAUNDRY_COOLDOWN_DAYS} 天洗衣冷却期（禁止推荐）"
                    )
                    blocked_reasons[iid] = reason
                    blocked_items.append(
                        {"id": iid, "name": item_name, "layer": layer, "reason": reason}
                    )
                else:
                    next_day = streak + 1
                    continue_streak_map[iid] = next_day
                    extra_tip = "（内搭打底 T 恤时允许连穿 2~3 天）" if cycle_label == "套头卫衣" else "（长裤允许连穿 2~3 天）"
                    continue_yesterday_items.append(
                        {
                            "id": iid,
                            "name": item_name,
                            "layer": layer,
                            "streak": streak,
                            "next_day": next_day,
                            "note": (
                                f"昨日已穿（已连穿 {streak} 天，{extra_tip}），"
                                f"温度与风格合适时可优先「续穿昨日」（今日为连穿第 {next_day} 天）"
                            ),
                        }
                    )
            elif 2 <= days_since_last <= LAUNDRY_COOLDOWN_DAYS:
                blocked_ids.add(iid)
                reason = (
                    f"{last_worn.isoformat()} 后已换下，处于 {LAUNDRY_COOLDOWN_DAYS} 天洗衣冷却期"
                    f"（冷却第 {days_since_last}/{LAUNDRY_COOLDOWN_DAYS} 天），今日禁止推荐"
                )
                blocked_reasons[iid] = reason
                blocked_items.append(
                    {"id": iid, "name": item_name, "layer": layer, "reason": reason}
                )

        elif cycle_type == "outer":
            if worn_yesterday:
                if streak >= OUTER_MAX_STREAK:
                    outer_rotation_items.append(
                        {
                            "id": iid,
                            "name": item_name,
                            "layer": layer,
                            "streak": streak,
                            "note": f"已连续穿着满 {streak} 天，建议今日换下轮换/洗护",
                        }
                    )
                else:
                    next_day = streak + 1
                    continue_streak_map[iid] = next_day
                    continue_yesterday_items.append(
                        {
                            "id": iid,
                            "name": item_name,
                            "layer": layer,
                            "streak": streak,
                            "next_day": next_day,
                            "note": (
                                f"昨日已穿（已连穿 {streak} 天，外套允许连穿 4~5 天），"
                                f"只要今日温度与防风需求匹配可直接「续穿昨日」（今日为连穿第 {next_day} 天）"
                            ),
                        }
                    )

    return {
        "recent_records": recent_records,
        "blocked_items": blocked_items,
        "blocked_ids": blocked_ids,
        "blocked_reasons": blocked_reasons,
        "continue_yesterday_items": continue_yesterday_items,
        "continue_streak_map": continue_streak_map,
        "outer_rotation_items": outer_rotation_items,
    }


def build_response_schema() -> types.Schema:
    """构建 Gemini 结构化输出 JSON Schema。"""
    plan_schema = types.Schema(
        type=types.Type.OBJECT,
        properties={
            "title": types.Schema(
                type=types.Type.STRING,
                description="简短搭配主题（4-10字）",
            ),
            "item_ids": types.Schema(
                type=types.Type.ARRAY,
                items=types.Schema(type=types.Type.STRING),
                description="仅限 wardrobe.json 中存在的单品 id 列表",
            ),
            "layering_note": types.Schema(
                type=types.Type.STRING,
                description="结合早中晚温差的穿脱方式与具体穿法细节建议（如敞开穿、挽袖、露下摆等，若有续穿昨日单品也可自然注明）",
            ),
            "shoe_suggestion": types.Schema(
                type=types.Type.STRING,
                description="按三明治法则给出的一句话配鞋颜色与风格建议（约18-34字，呼应上衣/内搭或外套颜色并与裤子形成区隔）",
            ),
            "highlight": types.Schema(
                type=types.Type.STRING,
                description="一句话搭配亮点（约30-60字，点出配色/材质碰撞/主角平衡，自然融入1个立即可做的穿法细节及续穿说明）",
            ),
        },
        required=["title", "item_ids", "layering_note", "shoe_suggestion", "highlight"],
    )

    return types.Schema(
        type=types.Type.OBJECT,
        properties={
            "weather_summary": types.Schema(
                type=types.Type.STRING,
                description="结合温差、体感、风力与降水的一句话今日天气人话概括",
            ),
            "plan_a": plan_schema,
            "plan_b": plan_schema,
            "tips": types.Schema(
                type=types.Type.STRING,
                description="一条简明实用的出门贴士（涵盖带伞、防风或早晚加减衣建议）",
            ),
        },
        required=["weather_summary", "plan_a", "plan_b", "tips"],
    )


def evaluate_heat_constraints(
    weather: dict[str, Any],
    items_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """根据怕热体质（+3~+5℃ 偏置）核算今日温区档位与超温偏厚单品清单（不预过滤衣橱，供提示与后置校验）。"""
    raw_min = float(weather["temp_min"])
    raw_max = float(weather["temp_max"])
    wind_max = float(weather["wind_speed_max"])

    adj_min_mid = round(raw_min + 4.0, 1)
    adj_max_mid = round(raw_max + 4.0, 1)
    adj_min_lo = round(raw_min + 3.0, 1)
    adj_max_hi = round(raw_max + 5.0, 1)

    heavy_outer_allowed = raw_max < 14.0 or (raw_min < 10.0 and wind_max >= 20.0)
    prefer_short_sleeve_inner = raw_max >= 18.0
    shorts_eligible = raw_max >= 22.0
    hot_day = (raw_max >= 25.0 and raw_min >= 18.0) or raw_max >= 27.0
    need_long_sleeve_layering = bool(weather["need_layering"]) and raw_min < 18.0 and not hot_day

    too_warm_reasons: dict[str, str] = {}
    for iid, item in items_by_id.items():
        tr = item.get("temp_range")
        tr_max = float(tr[1]) if isinstance(tr, list) and len(tr) >= 2 else 40.0
        layer = infer_item_layer(iid, items_by_id)
        category = str(item.get("category", ""))
        name = str(item.get("name", ""))

        reason = ""
        if not heavy_outer_allowed:
            if layer == "外层" and (tr_max <= 14.0 or "加绒" in name or "夹克" in name):
                reason = f"厚重外套(适温上限{int(tr_max)}℃)，未达降温启用门槛(最高温<14℃或早晚<10℃且大风)"
            elif category == "裤子" and (tr_max <= 18.0 or ("束脚" in name and raw_max >= 16.0)):
                reason = f"偏厚束脚卫裤(适温上限{int(tr_max)}℃)，仅明显降温天气启用"

        if not reason and prefer_short_sleeve_inner:
            if layer == "中层":
                reason = f"中层卫衣(适温上限{int(tr_max)}℃)，白天>=18℃(怕热体感约{fmt_num(adj_max_mid)}℃)严禁推荐"
            elif layer == "内搭" and "长袖" in name:
                reason = "长袖内搭，白天>=18℃应选短袖T恤"
            elif category == "裤子" and tr_max <= 22.0:
                reason = f"偏厚卫裤(适温上限{int(tr_max)}℃)，白天>=18℃应选薄款长裤或短裤"

        if not reason and hot_day and tr_max <= 26.0:
            reason = (
                f"偏厚/长袖款(适温上限仅{int(tr_max)}℃)，低于今日怕热体感"
                f"({fmt_num(adj_min_mid)}~{fmt_num(adj_max_mid)}℃)，偏热天气请换短袖/短裤或超薄夏装"
            )

        if reason:
            too_warm_reasons[iid] = reason

    return {
        "adj_min_mid": adj_min_mid,
        "adj_max_mid": adj_max_mid,
        "adj_min_lo": adj_min_lo,
        "adj_max_hi": adj_max_hi,
        "heavy_outer_allowed": heavy_outer_allowed,
        "prefer_short_sleeve_inner": prefer_short_sleeve_inner,
        "shorts_eligible": shorts_eligible,
        "hot_day": hot_day,
        "need_long_sleeve_layering": need_long_sleeve_layering,
        "too_warm_reasons": too_warm_reasons,
    }


def build_prompts(
    weather: dict[str, Any],
    available_items: list[dict[str, Any]],
    items_by_id: dict[str, dict[str, Any]],
    wear_analysis: dict[str, Any],
) -> tuple[str, str]:
    """构造 Gemini 的系统提示词与用户输入。"""
    has_shoes = any(item.get("category") == "鞋子" for item in available_items)

    compact_wardrobe: list[dict[str, Any]] = []
    for item in available_items:
        entry: dict[str, Any] = {
            "id": item["id"],
            "name": item["name"],
            "category": item["category"],
            "layer": item["layer"],
            "color": item["color"],
            "fit": item["fit"],
            "style": item["style"],
            "temp_range": item["temp_range"],
        }
        if item.get("windproof"):
            entry["windproof"] = True
        if item.get("waterproof"):
            entry["waterproof"] = True
        compact_wardrobe.append(entry)
    compact_wardrobe_json = "[\n" + ",\n".join(
        json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
        for entry in compact_wardrobe
    ) + "\n]"

    recent_records = wear_analysis["recent_records"]
    if recent_records:
        history_lines = []
        for rec in recent_records:
            names = [
                f"{iid}({items_by_id[iid]['name']}/{items_by_id[iid].get('layer', '')})"
                if iid in items_by_id
                else iid
                for iid in rec["item_ids"]
            ]
            day_tag = "昨日" if rec["days_ago"] == 1 else f"{rec['days_ago']}天前"
            history_lines.append(f"- {rec['date']}（{day_tag}）：{', '.join(names)}")
        history_text = "\n".join(history_lines)
    else:
        history_text = "无最近 7 天穿搭记录（首次运行或历史为空）。"

    blocked_items = wear_analysis["blocked_items"]
    blocked_text = (
        "\n".join(
            f"- {b['id']}（{b['name']} / {b['layer']}）：{b['reason']}"
            for b in blocked_items
        )
        if blocked_items
        else "无"
    )

    heat = evaluate_heat_constraints(weather, items_by_id)
    adj_min_mid = heat["adj_min_mid"]
    adj_max_mid = heat["adj_max_mid"]
    adj_min_lo = heat["adj_min_lo"]
    adj_max_hi = heat["adj_max_hi"]
    prefer_short_sleeve_inner = heat["prefer_short_sleeve_inner"]
    shorts_eligible = heat["shorts_eligible"]
    heavy_outer_allowed = heat["heavy_outer_allowed"]
    hot_day = heat["hot_day"]
    need_long_sleeve_layering = heat["need_long_sleeve_layering"]
    too_warm_reasons = heat["too_warm_reasons"]

    continue_items = [
        c for c in wear_analysis["continue_yesterday_items"] if c["id"] not in too_warm_reasons
    ]
    continue_text = (
        "\n".join(
            f"- {c['id']}（{c['name']} / {c['layer']}）：{c['note']}"
            for c in continue_items
        )
        if continue_items
        else "无（或昨日单品在今日偏热不建议续穿）"
    )

    outer_rotation_items = wear_analysis["outer_rotation_items"]
    rotation_text = (
        "\n".join(
            f"- {r['id']}（{r['name']} / {r['layer']}）：{r['note']}"
            for r in outer_rotation_items
        )
        if outer_rotation_items
        else "无"
    )

    slots_text = "\n".join(
        f"- {slot['label']}：{slot['weather_desc']}，气温 {fmt_num(slot['temp'])}℃，"
        f"体感 {fmt_num(slot['apparent_temp'])}℃，风速 {fmt_num(slot['wind_speed'])} km/h，"
        f"降水概率 {slot['precip_prob']}%"
        for slot in weather["slots"]
    )

    system_instruction = (
        OUTFIT_SYSTEM_PROMPT
        + "\n\n### 输出格式与卡片字段映射（严格遵守）\n"
        "- 仅输出符合 JSON Schema 的合法 JSON，严禁输出任何多余解释文字。\n"
        "- 严格保留原有字段结构（weather_summary、plan_a、plan_b、tips），每套方案必须包含完整上装与下装的真实 wardrobe id，且严禁选中洗衣冷却/禁穿期单品。\n"
        "- `title`：4~10 字简短搭配主题，体现今日风格氛围（如阳光清爽学院 / 美式轻复古叠穿 / 都市机能休闲 / Clean Fit）。\n"
        "- `layering_note`：结合早中晚温差写清穿脱时机，并自然融入具体穿法细节（如挽袖、敞开穿、露内搭下摆等）；若有续穿昨日单品也可自然注明“续穿昨日”。\n"
        "- `shoe_suggestion`：严格按【三明治法则】给出一句具体配鞋建议（约 18~34 字，写明鞋履颜色/风格及其与上衣或外套的呼应关系，不要在 item_ids 中编造鞋子）。\n"
        "- `highlight`：一句话精炼搭配亮点（约 30~60 字，适配卡片 2 行展示），点出配色/材质碰撞/唯一主角平衡，并顺手融入 1 个立即可做的穿法微调动作；若沿用昨日卫衣/裤子/外套，请在理由中自然注明“续穿昨日”。\n"
        "- `tips`：一条简明实用的出门贴士（涵盖风力/降水带伞提醒与早晚温差加减衣建议）。"
    )

    too_warm_text = (
        "\n".join(
            f"- {iid}（{items_by_id[iid]['name']}）：{reason}"
            for iid, reason in too_warm_reasons.items()
        )
        if too_warm_reasons
        else "无（今日较冷，厚款单品均已解锁）"
    )

    shoe_note = (
        "1. 只能从下方 wardrobe 列表中挑选单品并填写其准确 id，严禁编造不存在的衣服或 id。"
        if has_shoes
        else "1. 只能从下方 wardrobe 列表中挑选单品并填写其准确 id，严禁编造不存在的衣服或 id；"
        "衣橱暂不含鞋子，请勿在 item_ids 中编造鞋子，而是在 shoe_suggestion 中严格按【三明治法则】给出具体配鞋建议。"
    )

    user_prompt = f"""请严格遵循系统提示词中的【穿搭对象档案】、【气候适配】、【穿着周期与洗衣冷却】、【核心审美法则】及【双方案差异化要求】，结合以下今日数据生成 Plan A 与 Plan B。

【今日天气｜{weather['location']} {weather['date']} ({weather['weekday_cn']})】
- 天气概况：{weather['weather_desc']}
- 全天预报温度：{fmt_num(weather['temp_min'])}℃ ~ {fmt_num(weather['temp_max'])}℃（昼夜温差 {fmt_num(weather['temp_diff'])}℃）
- 怕热体质等效参考温度（预报 +3~+5℃）：约 {fmt_num(adj_min_mid)}℃ ~ {fmt_num(adj_max_mid)}℃（匹配 temp_range 参考区间 {fmt_num(adj_min_lo)}℃ ~ {fmt_num(adj_max_hi)}℃）
- 最大风速：{fmt_num(weather['wind_speed_max'])} km/h（约 {weather['wind_level']} 级风）
- 最大降水概率：{weather['precip_prob_max']}%
- 分时段预报：
{slots_text}
- 关键判定：
  * 是否属于偏热夏感天气（最高温 >= 25℃ 且早晚 >= 18℃，或最高温 >= 27℃；严禁长袖牛仔衬衫/卫衣/长卫裤，优先短袖单穿或短袖薄衬衫 + 短裤）：{'是' if hot_day else '否'}
  * 是否需要长袖薄外套应对早晚偏凉（温差 >= 6℃ 且最低温 < 18℃ 且非偏热天气）：{'是' if need_long_sleeve_layering else '否'}
  * 风大(>=20 km/h)或降水概率 >= 30%（优先防风单品并在 tips 提醒带伞）：{'是' if weather['need_windproof_or_umbrella'] else '否'}
  * 白天最高温 >= 18℃（内搭一律短袖T恤，严禁卫衣/长袖打底/厚束脚卫裤）：{'是' if prefer_short_sleeve_inner else '否'}
  * 白天最高温 >= 22℃（下装可直接配短裤；偏热天气优先短裤）：{'是' if shorts_eligible else '否'}
  * 是否达到厚重单品启用门槛（全天最高温 < 14℃，或早晚 < 10℃ 且大风）：{'是' if heavy_outer_allowed else '否'}

【今日按怕热体质（+4℃ 体感）判定超温偏厚、禁止推荐的单品】
{too_warm_text}

【最近 {HISTORY_LOOKBACK_DAYS} 天穿搭流水】
{history_text}

【单品穿着周期与洗衣状态（已基于近 7 天历史自动核算）】
1) 禁止推荐（洗衣冷却中 / 已连穿满周期，严禁放入 Plan A 或 Plan B）：
{blocked_text}

2) 可优先「续穿昨日」的单品（温度与风格合适时优先沿用，并在理由中自然注明“续穿昨日”）：
{continue_text}

3) 已连穿满 4~5 天建议换下的外套：
{rotation_text}

【可用衣橱 wardrobe（全部 available=true 的 {len(compact_wardrobe)} 件单品）】
{compact_wardrobe_json}

【本次输出核对要点】
{shoe_note}
2. 严格按今日怕热等效温度（约 {fmt_num(adj_min_mid)}~{fmt_num(adj_max_mid)}℃）选衣，**严禁选用上方【超温偏厚、禁止推荐】与【洗衣冷却】列表中的任何单品**，绝不为了叠穿造型穿厚出汗。
3. Plan A 与 Plan B 尽量不共用核心上衣/外套，并切换不同风格氛围；每套在 layering_note / highlight 中自然落地下摆、挽袖、敞开穿等具体穿法动作，并在 shoe_suggestion 中给出三明治配鞋建议。
4. 严格按 JSON Schema 输出合法 JSON。
"""
    return system_instruction, user_prompt


def parse_json_text(text: str) -> dict[str, Any]:
    """解析 Gemini 返回的 JSON 文本（兼容偶发 Markdown 代码块包裹）。"""
    cleaned = (text or "").strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    return json.loads(cleaned)


def sort_item_ids(item_ids: list[str], items_by_id: dict[str, dict[str, Any]]) -> list[str]:
    """去重并按 外层 -> 中层 -> 内搭 -> 下装 顺序排列单品 ID。"""
    unique_ids: list[str] = []
    seen: set[str] = set()
    for iid in item_ids:
        if iid not in seen:
            seen.add(iid)
            unique_ids.append(iid)

    return sorted(
        unique_ids,
        key=lambda iid: (
            LAYER_ORDER.get(items_by_id[iid].get("layer", ""), 99),
            unique_ids.index(iid),
        ),
    )


def validate_recommendation(
    result: dict[str, Any],
    items_by_id: dict[str, dict[str, Any]],
    blocked_ids: set[str],
    weather: dict[str, Any] | None = None,
    blocked_reasons: dict[str, str] | None = None,
) -> tuple[bool, list[str]]:
    """校验 AI 返回的方案结构、单品 ID 合法性、细分品类洗衣冷却约束及怕热温度硬防线。"""
    errors: list[str] = []
    reasons_map = blocked_reasons or {}
    has_upper_in_wardrobe = any(
        item.get("category") in ("上衣", "外套") for item in items_by_id.values()
    )
    has_lower_in_wardrobe = any(
        item.get("category") == "裤子" for item in items_by_id.values()
    )

    clean_count_by_layer: dict[str, int] = {}
    for iid, item in items_by_id.items():
        if iid not in blocked_ids:
            layer = infer_item_layer(iid, items_by_id)
            clean_count_by_layer[layer] = clean_count_by_layer.get(layer, 0) + 1

    too_warm_reasons: dict[str, str] = {}
    cool_clean_count_by_cat: dict[str, int] = {}
    if weather is not None:
        too_warm_reasons = evaluate_heat_constraints(weather, items_by_id)["too_warm_reasons"]
        for iid, item in items_by_id.items():
            if iid not in blocked_ids and iid not in too_warm_reasons:
                cat = str(item.get("category", ""))
                cool_clean_count_by_cat[cat] = cool_clean_count_by_cat.get(cat, 0) + 1

    for plan_key in ("plan_a", "plan_b"):
        plan = result.get(plan_key)
        if not isinstance(plan, dict):
            errors.append(f"缺少 {plan_key} 字段或格式不正确。")
            continue

        raw_ids = plan.get("item_ids")
        if not isinstance(raw_ids, list) or not raw_ids:
            errors.append(f"{plan_key}.item_ids 为空。")
            continue

        invalid_ids = [iid for iid in raw_ids if iid not in items_by_id]
        if invalid_ids:
            errors.append(f"{plan_key} 包含衣橱中不存在的 id：{invalid_ids}")
            continue

        plan["item_ids"] = sort_item_ids(raw_ids, items_by_id)
        categories = {items_by_id[iid].get("category") for iid in plan["item_ids"]}
        if has_upper_in_wardrobe and not (categories & {"上衣", "外套"}):
            errors.append(f"{plan_key} 缺少上衣或外套。")
        if has_lower_in_wardrobe and "裤子" not in categories:
            errors.append(f"{plan_key} 缺少裤子/下装。")

        violated_cooldown: list[str] = []
        for iid in plan["item_ids"]:
            if iid not in blocked_ids:
                continue
            item = items_by_id[iid]
            cat = str(item.get("category", ""))
            layer = infer_item_layer(iid, items_by_id)
            has_clean_alt = (
                cat == "外套"
                or (
                    cool_clean_count_by_cat.get(cat, 0) >= 1
                    if weather is not None
                    else clean_count_by_layer.get(layer, 0) >= 1
                )
            )
            if has_clean_alt:
                detail = f"：{reasons_map[iid]}" if iid in reasons_map else ""
                violated_cooldown.append(f"{iid}({item['name']}{detail})")
        if violated_cooldown:
            errors.append(
                f"{plan_key} 选中了处于洗衣冷却/禁穿期的单品（短裤/短袖/长袖上衣严禁连穿）：{'; '.join(violated_cooldown)}"
            )

        if too_warm_reasons:
            violated_heat: list[str] = []
            for iid in plan["item_ids"]:
                if iid not in too_warm_reasons:
                    continue
                cat = str(items_by_id[iid].get("category", ""))
                # 外套本身可省略（直接单穿短袖上衣）；上衣/裤子需确保有清爽替代品时再拦截，防止死锁
                has_cooler_alt = (
                    cat == "外套"
                    or cool_clean_count_by_cat.get(cat, 0) >= 1
                )
                if has_cooler_alt:
                    violated_heat.append(
                        f"{iid}({items_by_id[iid]['name']}：{too_warm_reasons[iid]})"
                    )
            if violated_heat:
                errors.append(
                    f"{plan_key} 违反怕热体质温区规则，选用了偏厚/超温单品：{'; '.join(violated_heat)}"
                )

    return len(errors) == 0, errors


NEUTRAL_COLORS = {
    "白", "奶白", "米白", "黑", "炭灰", "深灰", "花灰", "浅花灰",
    "深蓝", "深藏蓝", "藏蓝",
}
LIGHT_TONE_COLORS = {"白", "奶白", "米白", "浅花灰", "浅蓝", "浅蓝白条纹", "白灰渐变"}
DARK_TONE_COLORS = {"黑", "炭灰", "深灰", "深蓝", "深藏蓝", "藏蓝", "军绿", "绿蓝格纹", "紫色", "灰紫"}
GREY_KNIT_COLORS = {"花灰", "浅花灰", "深灰", "炭灰", "白灰渐变"}
HERO_ITEM_KEYWORDS = (
    "向日葵", "大树", "棕榈", "人物", "扎染", "满印", "格纹", "条纹", "荧光", "紫色", "芥末绿",
)


def _color_tone(color: str) -> str:
    if color in LIGHT_TONE_COLORS:
        return "light"
    if color in DARK_TONE_COLORS:
        return "dark"
    return "mid"


def _is_visual_hero(item: dict[str, Any]) -> bool:
    name = str(item.get("name", ""))
    color = str(item.get("color", ""))
    return any(kw in name or kw in color for kw in HERO_ITEM_KEYWORDS)


def _is_pajama_clash(upper_items: list[dict[str, Any]], bottom_item: dict[str, Any]) -> bool:
    """检查是否存在同色系针织卫衣 + 针织卫裤的睡衣套装感。"""
    b_name = str(bottom_item.get("name", ""))
    b_color = str(bottom_item.get("color", ""))
    if "卫裤" not in b_name:
        return False
    for u in upper_items:
        u_layer = str(u.get("layer", ""))
        u_name = str(u.get("name", ""))
        u_color = str(u.get("color", ""))
        if u_layer == "中层" or "卫衣" in u_name:
            if u_color == b_color or (u_color in GREY_KNIT_COLORS and b_color in GREY_KNIT_COLORS):
                return True
    return False


def _sandwich_shoe_suggestion(
    upper_items: list[dict[str, Any]],
    bottom_item: dict[str, Any],
) -> str:
    """按三明治法则生成配鞋建议：呼应上衣/内搭或外套颜色，与下装拉开区隔。"""
    b_tone = _color_tone(str(bottom_item.get("color", "")))
    primary_upper = upper_items[-1] if upper_items else {}
    u_tone = _color_tone(str(primary_upper.get("color", "")))
    if b_tone == "dark":
        return "建议配米白/灰白复古跑鞋或小白鞋，呼应浅色上装并与深色下装拉开层次。"
    if b_tone == "light":
        if u_tone == "dark":
            return "建议配炭灰/深蓝或黑白拼色板鞋，呼应深色上装并压住浅色下装。"
        return "建议配灰白或深灰复古跑鞋，稳住浅色下装线条又保持整体清爽。"
    return "建议配干净小白鞋或灰白复古跑鞋，呼应上装主调并与裤脚形成自然区隔。"


def _pick_best_combo(
    candidate_uppers: list[list[dict[str, Any]]],
    candidate_bottoms: list[dict[str, Any]],
    continue_ids: set[str],
    need_windproof: bool,
    prefer_shorts: bool,
    avoid_upper_ids: set[str] | None = None,
    avoid_bottom_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """按中性色优先、明暗对比、防睡衣感与唯一视觉主角原则，为兜底引擎选出最高分组合。"""
    avoid_u = avoid_upper_ids or set()
    avoid_b = avoid_bottom_ids or set()
    best_score = -10_000.0
    best_combo: list[dict[str, Any]] = []

    for u_list in candidate_uppers:
        u_ids = {u["id"] for u in u_list}
        for b in candidate_bottoms:
            score = 0.0
            if u_ids & avoid_u:
                score -= 120.0
            if b["id"] in avoid_b:
                score -= 40.0

            if _is_pajama_clash(u_list, b):
                score -= 200.0

            combo = [*u_list, b]
            hero_count = sum(1 for it in combo if _is_visual_hero(it))
            if hero_count > 1:
                score -= 90.0 * (hero_count - 1)
            elif hero_count == 1:
                score += 8.0

            # 中性色优先
            for it in combo:
                c = str(it.get("color", ""))
                if c in NEUTRAL_COLORS:
                    score += 14.0
                elif c in {"雾蓝", "浅蓝", "军绿", "浅蓝白条纹"}:
                    score += 10.0

            # 明暗对比：上浅下深 / 上深下浅加分，上下同色扣分
            b_color = str(b.get("color", ""))
            b_tone = _color_tone(b_color)
            main_upper = u_list[-1]
            u_color = str(main_upper.get("color", ""))
            u_tone = _color_tone(u_color)
            if u_color == b_color:
                score -= 45.0
            elif u_tone != b_tone:
                score += 18.0

            # 若有外层 + 内搭，鼓励内外拉开色差
            if len(u_list) >= 2:
                outer_c = str(u_list[0].get("color", ""))
                inner_c = str(u_list[-1].get("color", ""))
                if outer_c == inner_c:
                    score -= 35.0
                elif _color_tone(outer_c) != _color_tone(inner_c):
                    score += 16.0

            # 续穿昨日（仅合法的长裤/外套/卫衣）优先
            for it in combo:
                if it["id"] in continue_ids:
                    score += 22.0

            # 防风 / 短裤适配加分
            if need_windproof and any(it.get("windproof") for it in u_list):
                score += 25.0
            if prefer_shorts and is_shorts_item(b):
                score += 20.0

            # 材质碰撞加分（梭织牛仔/衬衫/夹克 × 针织）
            names_joined = " ".join(str(it.get("name", "")) for it in combo)
            has_woven = any(k in names_joined for k in ("牛仔", "衬衫", "夹克", "防晒衣"))
            has_knit = any(k in names_joined for k in ("T恤", "卫衣", "卫裤", "针织"))
            if has_woven and has_knit:
                score += 12.0

            if score > best_score:
                best_score = score
                best_combo = combo

    return best_combo


def build_local_fallback_recommendation(
    weather: dict[str, Any],
    available_items: list[dict[str, Any]],
    items_by_id: dict[str, dict[str, Any]],
    wear_analysis: dict[str, Any],
) -> dict[str, Any]:
    """当 Gemini 全部重试仍不可用时，按本地四档怕热温区、洗衣冷却与基础配色规则生成兜底方案。"""
    heat = evaluate_heat_constraints(weather, items_by_id)
    blocked_ids = set(wear_analysis.get("blocked_ids") or set())
    too_warm_ids = set(heat["too_warm_reasons"].keys())
    continue_ids = {
        c["id"]
        for c in (wear_analysis.get("continue_yesterday_items") or [])
        if c["id"] not in too_warm_ids and c["id"] not in blocked_ids
    }

    def _is_too_thin(item: dict[str, Any]) -> bool:
        tr = item.get("temp_range")
        tr_min = float(tr[0]) if isinstance(tr, list) and len(tr) >= 1 else -10.0
        # 偏冷/微凉天气不选最低适温接近或高于当日怕热最高体感的夏装（如 17℃ 天不穿 22~35℃ 防晒衣或 20℃ 短袖衬衫）
        return tr_min >= heat["adj_max_mid"] - 1.0

    def eligible(predicate: Any) -> list[dict[str, Any]]:
        strict = [
            it for it in available_items
            if it["id"] not in blocked_ids
            and it["id"] not in too_warm_ids
            and not _is_too_thin(it)
            and predicate(it)
        ]
        if strict:
            return strict
        temp_ok = [
            it for it in available_items
            if it["id"] not in blocked_ids and it["id"] not in too_warm_ids and predicate(it)
        ]
        if temp_ok:
            return temp_ok
        cool_only = [it for it in available_items if it["id"] not in too_warm_ids and predicate(it)]
        if cool_only:
            return cool_only
        clean_only = [it for it in available_items if it["id"] not in blocked_ids and predicate(it)]
        if clean_only:
            return clean_only
        return [it for it in available_items if predicate(it)]

    outers = eligible(lambda it: infer_item_layer(it["id"], items_by_id) == "外层")
    mids = eligible(lambda it: infer_item_layer(it["id"], items_by_id) == "中层")
    inners = eligible(lambda it: infer_item_layer(it["id"], items_by_id) == "内搭")
    bottoms = eligible(lambda it: it.get("category") == "裤子")

    # 构建符合当前温区档位的候选上装组合（单穿 / 轻叠穿 / 保暖叠穿）
    upper_combos: list[list[dict[str, Any]]] = []
    if heat["hot_day"]:
        # 偏热夏感：单穿短袖 T / Polo，或短袖 T + 短袖衬衫/超薄防晒衣
        for t in inners:
            upper_combos.append([t])
        for o in outers:
            for t in inners:
                upper_combos.append([o, t])
    elif heat["prefer_short_sleeve_inner"]:
        # 温暖（18~24℃）：早晚偏凉或大风/降雨时优先短袖 T + 薄外套/薄衬衫，否则也可单穿短袖
        if heat["need_long_sleeve_layering"] or weather["need_windproof_or_umbrella"]:
            for o in outers:
                for t in inners:
                    upper_combos.append([o, t])
            if not upper_combos:
                for t in inners:
                    upper_combos.append([t])
        else:
            for t in inners:
                upper_combos.append([t])
            for o in outers:
                for t in inners:
                    upper_combos.append([o, t])
    elif not heat["heavy_outer_allowed"]:
        # 微凉（14~17℃）：套头卫衣 + 内搭打底 T，或薄外套 + 内搭 T
        for m in mids:
            if inners:
                for t in inners[:6]:
                    upper_combos.append([m, t])
            else:
                upper_combos.append([m])
        for o in outers:
            for t in inners:
                upper_combos.append([o, t])
    else:
        # 明显降温（<14℃ 或早晚 <10℃ 且大风）：保暖外套 + 内搭/卫衣
        for o in outers:
            for t in inners:
                upper_combos.append([o, t])
            for m in mids:
                upper_combos.append([o, m])
        if not upper_combos:
            for m in mids:
                upper_combos.append([m])

    if not upper_combos:
        for it in inners or mids or outers:
            upper_combos.append([it])

    # 在 18~24℃ 非偏热天气下，若温度 < 22℃ 优先薄款长裤
    if not heat["shorts_eligible"]:
        long_bottoms = [b for b in bottoms if not is_shorts_item(b)]
        if long_bottoms:
            bottoms = long_bottoms

    need_windproof = bool(weather["need_windproof_or_umbrella"])
    prefer_shorts = bool(heat["hot_day"])

    combo_a = _pick_best_combo(
        candidate_uppers=upper_combos,
        candidate_bottoms=bottoms,
        continue_ids=continue_ids,
        need_windproof=need_windproof,
        prefer_shorts=prefer_shorts,
    )
    a_upper_ids = {it["id"] for it in combo_a if it.get("category") != "裤子"}
    a_bottom_ids = {it["id"] for it in combo_a if it.get("category") == "裤子"}

    combo_b = _pick_best_combo(
        candidate_uppers=upper_combos,
        candidate_bottoms=bottoms,
        continue_ids=set(),
        need_windproof=need_windproof,
        prefer_shorts=prefer_shorts,
        avoid_upper_ids=a_upper_ids,
        avoid_bottom_ids=a_bottom_ids,
    )

    def format_plan(combo: list[dict[str, Any]], is_primary: bool) -> dict[str, Any]:
        item_ids = sort_item_ids([it["id"] for it in combo], items_by_id)
        ordered = [items_by_id[iid] for iid in item_ids]
        uppers = [it for it in ordered if it.get("category") != "裤子"]
        bottom = next((it for it in ordered if it.get("category") == "裤子"), ordered[-1])
        has_outer = any(infer_item_layer(it["id"], items_by_id) == "外层" for it in uppers)
        cont_names = [it["name"] for it in ordered if it["id"] in continue_ids]
        cont_note = f"（续穿昨日：{cont_names[0]}）" if cont_names else ""

        if heat["hot_day"]:
            title = "清爽 Clean Fit 短打" if is_primary else "透气街头休闲备选"
            layering_note = (
                f"白天气温偏高，外搭敞开穿拉出纵向线条，热时随时脱掉单穿短袖最清爽{cont_note}。"
                if has_outer
                else f"全天体感偏热，直接单穿宽松短袖配短裤最透气，微卷袖口更显利落{cont_note}。"
            )
        elif heat["prefer_short_sleeve_inner"]:
            title = "轻盈叠穿 Clean Fit" if is_primary else "日常清爽通勤备选"
            layering_note = (
                f"早晚微凉套上外层并挽袖至小臂，中午直接单穿短袖内搭不闷汗{cont_note}。"
                if has_outer
                else f"白天温暖，单穿短袖配轻便下装即可保持干爽利落{cont_note}。"
            )
        elif not heat["heavy_outer_allowed"]:
            title = "微凉层次日常" if is_primary else "复古简约备选"
            layering_note = f"微凉天气注意叠穿层次，内搭打底 T 适当露出 2~3cm 下摆更显比例{cont_note}。"
        else:
            title = "降温防风保暖" if is_primary else "机能休闲防寒备选"
            layering_note = f"降温天气外层拉链/扣子按风力随时调节，进室内方便穿脱{cont_note}。"

        colors = " + ".join(dict.fromkeys(str(it.get("color", "")) for it in ordered if it.get("color")))
        highlight = (
            f"中性色系（{colors}）明暗呼应干净耐看，严格避开冷却与超温单品，清爽利落不显闷{cont_note}。"
        )
        return {
            "title": title,
            "item_ids": item_ids,
            "layering_note": layering_note,
            "shoe_suggestion": _sandwich_shoe_suggestion(uppers, bottom),
            "highlight": highlight,
        }

    weather_summary = (
        f"今日{weather['weather_desc']}，预报 {fmt_num(weather['temp_min'])}~{fmt_num(weather['temp_max'])}℃"
        f"（怕热体感约 {fmt_num(heat['adj_min_mid'])}~{fmt_num(heat['adj_max_mid'])}℃），"
        f"温差 {fmt_num(weather['temp_diff'])}℃，最大风速 {fmt_num(weather['wind_speed_max'])} km/h。"
    )

    tip_parts: list[str] = []
    if weather["precip_prob_max"] >= 30:
        tip_parts.append(f"降水概率 {weather['precip_prob_max']}%，出门记得带折叠伞")
    if weather["wind_speed_max"] >= 20.0:
        tip_parts.append(f"海风偏大（{weather['wind_level']}级），注意防风")
    if heat["hot_day"]:
        tip_parts.append("白天怕热体感偏高，尽量选清爽短袖短裤并注意补水")
    elif heat["need_long_sleeve_layering"]:
        tip_parts.append("早晚与中午温差明显，建议按时段灵活穿脱外层")
    else:
        tip_parts.append("按早中晚体感随时微调衣着，保持干爽舒适")
    tips = "；".join(tip_parts) + "。"

    return {
        "weather_summary": weather_summary,
        "plan_a": format_plan(combo_a, is_primary=True),
        "plan_b": format_plan(combo_b, is_primary=False),
        "tips": tips,
    }


def _call_gemini_content(
    client: genai.Client,
    model_name: str,
    prompt: str,
    system_instruction: str,
    schema: types.Schema,
    thinking_mode_cache: dict[str, str],
) -> Any:
    """调用 Gemini 生成内容，优先启用轻量 thinking 预算以提速；若模型不支持则自动降级 thinking 配置。"""
    modes_order = ("budget", "level_low", "none")
    start_mode = thinking_mode_cache.get(model_name, "budget")
    start_idx = modes_order.index(start_mode) if start_mode in modes_order else 0

    for mode in modes_order[start_idx:]:
        cfg_kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "response_mime_type": "application/json",
            "response_schema": schema,
            "temperature": 0.7,
        }
        if mode == "budget":
            cfg_kwargs["thinking_config"] = types.ThinkingConfig(
                thinking_budget=GEMINI_THINKING_BUDGET
            )
        elif mode == "level_low" and hasattr(types, "ThinkingLevel"):
            cfg_kwargs["thinking_config"] = types.ThinkingConfig(
                thinking_level=types.ThinkingLevel.LOW
            )

        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
            thinking_mode_cache[model_name] = mode
            return resp
        except Exception as exc:
            err_lower = str(exc).lower()
            is_thinking_unsupported = mode != "none" and (
                "thinking" in err_lower
                and any(tok in err_lower for tok in ("400", "invalid_argument", "unsupported", "not support"))
            )
            if is_thinking_unsupported:
                continue
            raise

    raise RuntimeError(f"模型 {model_name} 调用失败")


def generate_outfit_recommendation(
    weather: dict[str, Any],
    available_items: list[dict[str, Any]],
    items_by_id: dict[str, dict[str, Any]],
    wear_analysis: dict[str, Any],
    api_key: str,
    max_rounds: int = GEMINI_MAX_ROUNDS,
    round_backoff_seconds: float = GEMINI_ROUND_BACKOFF_SECONDS,
) -> tuple[dict[str, Any], str]:
    """调用 Gemini API 生成穿搭方案；支持 90s 超时、思考预算控制、2 轮跨模型退避重试与本地规则兜底。"""
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=GEMINI_HTTP_TIMEOUT_MS),
    )
    system_instruction, base_prompt = build_prompts(
        weather=weather,
        available_items=available_items,
        items_by_id=items_by_id,
        wear_analysis=wear_analysis,
    )
    schema = build_response_schema()
    blocked_ids = wear_analysis["blocked_ids"]
    blocked_reasons = wear_analysis.get("blocked_reasons") or {}
    model_candidates = resolve_gemini_models()
    thinking_mode_cache: dict[str, str] = {}

    all_failures: list[str] = []

    for round_idx in range(1, max_rounds + 1):
        round_failures: list[str] = []
        if round_idx > 1:
            print(
                f"      [RETRY] 正在进行第 {round_idx}/{max_rounds} 轮候选模型轮询"
                f"（{' -> '.join(model_candidates)}）..."
            )

        for idx, model_name in enumerate(model_candidates):
            prompt = base_prompt
            last_error = ""

            for attempt in range(1, 3):
                response = None
                for api_try in range(1, 3):
                    try:
                        response = _call_gemini_content(
                            client=client,
                            model_name=model_name,
                            prompt=prompt,
                            system_instruction=system_instruction,
                            schema=schema,
                            thinking_mode_cache=thinking_mode_cache,
                        )
                        break
                    except Exception as exc:
                        err_text = str(exc)
                        last_error = f"API 调用异常：{err_text}"
                        # 仅对瞬时断连做 1 次 2 秒原地重试；503/504/超时直接顺延下一个候选模型以加快本轮降级
                        is_quick_disconnect = any(
                            token in err_text
                            for token in ("disconnected", "ConnectionReset", "RemoteProtocolError")
                        )
                        if is_quick_disconnect and api_try == 1:
                            time.sleep(2)
                            continue
                        break

                if response is None:
                    break

                raw_text = response.text or ""
                try:
                    data = parse_json_text(raw_text)
                except json.JSONDecodeError as exc:
                    last_error = f"第 {attempt} 次返回不是合法 JSON：{exc}"
                    prompt = (
                        base_prompt
                        + "\n\n【修正要求】上一次输出无法解析为合法 JSON，请严格仅输出符合 Schema 的 JSON。"
                    )
                    continue

                is_valid, errors = validate_recommendation(
                    data,
                    items_by_id,
                    blocked_ids,
                    weather=weather,
                    blocked_reasons=blocked_reasons,
                )
                if is_valid:
                    return data, model_name

                last_error = "; ".join(errors)
                prompt = (
                    base_prompt
                    + "\n\n【修正要求】上一次输出未通过校验，存在以下问题：\n- "
                    + "\n- ".join(errors)
                    + "\n请严格只从提供的 wardrobe 中选择真实存在、未处于洗衣冷却/禁穿期、且符合今日怕热体感温度（未超温偏厚）的单品 id，并保证每套都有完整上装与下装。"
                )

            round_failures.append(f"R{round_idx}:{model_name}: {last_error}")
            if idx < len(model_candidates) - 1:
                next_model = model_candidates[idx + 1]
                print(
                    f"      [WARN] 第 {round_idx} 轮模型 {model_name} 失败（{last_error}），自动降级至 {next_model}..."
                )

        all_failures.extend(round_failures)
        if round_idx < max_rounds:
            print(
                f"      [WARN] 第 {round_idx}/{max_rounds} 轮全部候选模型均失败，"
                f"等待 {int(round_backoff_seconds)} 秒后重试下一轮..."
            )
            if round_backoff_seconds > 0:
                time.sleep(round_backoff_seconds)

    print(
        f"      [WARN] 全部 {max_rounds} 轮 Gemini 调用均失败，自动启用本地规则兜底引擎"
        f"（失败记录数：{len(all_failures)}）。"
    )
    fallback_rec = build_local_fallback_recommendation(
        weather=weather,
        available_items=available_items,
        items_by_id=items_by_id,
        wear_analysis=wear_analysis,
    )
    return fallback_rec, LOCAL_FALLBACK_MODEL_TAG


def load_cjk_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """跨平台加载支持中文的清晰无衬线字体（兼容 Windows / Ubuntu / macOS）。"""
    if bold:
        candidates = [
            "C:/Windows/Fonts/msyhbd.ttc",
            "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/Dengb.ttf",
            "C:/Windows/Fonts/simhei.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Medium.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
        ]
    else:
        candidates = [
            "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/Deng.ttf",
            "C:/Windows/Fonts/simhei.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/STHeiti Light.ttc",
        ]

    # 额外动态扫描 Linux 字体目录，兼容不同发行版的 Noto CJK 安装路径
    linux_font_root = Path("/usr/share/fonts")
    if linux_font_root.exists():
        for pattern in ("*NotoSansCJK*Bold*.ttc", "*NotoSansCJK*.ttc", "*CJK*.otf", "*CJK*.ttf"):
            for found in sorted(linux_font_root.rglob(pattern)):
                found_str = str(found)
                if found_str not in candidates:
                    candidates.append(found_str)

    for font_path in candidates:
        if not Path(font_path).exists():
            continue
        # NotoSansCJK .ttc 中索引 2 通常是简体中文 SC，不存在时回退索引 0
        indices = (2, 0) if "NotoSansCJK" in font_path and font_path.endswith(".ttc") else (0,)
        for idx in indices:
            try:
                return ImageFont.truetype(font_path, size=size, index=idx)
            except Exception:
                continue

    return ImageFont.load_default()


def wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    max_lines: int = 2,
) -> list[str]:
    """按像素宽度将中英文混排文本换行，并在超出最大行数时加省略号。"""
    clean = str(text or "").strip().replace("\n", " ")
    if not clean:
        return []

    lines: list[str] = []
    current = ""
    for ch in clean:
        candidate = current + ch
        if draw.textlength(candidate, font=font) <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = ch
            if len(lines) == max_lines:
                break

    if len(lines) < max_lines and current:
        lines.append(current)
    elif len(lines) == max_lines and current:
        # 仍有剩余字符，对最后一行追加省略号
        last = lines[-1]
        while last and draw.textlength(last + "…", font=font) > max_width:
            last = last[:-1]
        lines[-1] = (last + "…") if last else "…"

    return lines


def draw_color_swatch(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    size: int,
    color_name: str,
    circle: bool = False,
) -> None:
    """绘制单色或双色拼接色卡（带浅灰描边，确保白色/米白色清晰可见）。"""
    swatches = COLOR_SWATCH_MAP.get(color_name, ("#CBD5E1",))
    if circle:
        if len(swatches) == 1:
            draw.ellipse((x, y, x + size, y + size), fill=swatches[0], outline="#CBD5E1", width=2)
        else:
            draw.pieslice((x, y, x + size, y + size), start=90, end=270, fill=swatches[0])
            draw.pieslice((x, y, x + size, y + size), start=270, end=90, fill=swatches[1])
            draw.ellipse((x, y, x + size, y + size), outline="#CBD5E1", width=2)
        return

    radius = 6
    if len(swatches) == 1:
        draw.rounded_rectangle(
            (x, y, x + size, y + size),
            radius=radius,
            fill=swatches[0],
            outline="#CBD5E1",
            width=2,
        )
    else:
        mid = x + size // 2
        draw.rounded_rectangle((x, y, x + size, y + size), radius=radius, fill=swatches[0])
        draw.rectangle((mid, y + 1, x + size - 1, y + size - 1), fill=swatches[1])
        draw.rounded_rectangle(
            (x, y, x + size, y + size),
            radius=radius,
            outline="#CBD5E1",
            width=2,
        )


def render_svg_to_image(svg_path: Path, size: int) -> Image.Image:
    """使用 resvg-py 将单个衣服 SVG 矢量图无损渲染为透明背景 RGBA Image。"""
    png_bytes = resvg_py.svg_to_bytes(svg_path=str(svg_path), width=size, height=size)
    return Image.open(io.BytesIO(png_bytes)).convert("RGBA")


def compose_outfit_image(
    weather: dict[str, Any],
    recommendation: dict[str, Any],
    items_by_id: dict[str, dict[str, Any]],
    continue_streak_map: dict[str, int] | None = None,
    output_path: Path = OUTPUT_IMAGE_PATH,
) -> Path:
    """根据 Plan A 单品 ID 合成 Flat-lay 穿搭手账风 PNG 卡片并保存至 output/today_outfit.png。"""
    plan_a = recommendation["plan_a"]
    item_ids: list[str] = list(plan_a.get("item_ids", []))
    continue_map = continue_streak_map or {}

    width, height = 960, 1080
    canvas = Image.new("RGBA", (width, height), "#F6F3EC")
    draw = ImageDraw.Draw(canvas)

    # 1. 手账风淡雅纸感圆点底纹
    for dy in range(24, height - 16, 24):
        for dx in range(24, width - 16, 24):
            draw.ellipse((dx - 1, dy - 1, dx + 1, dy + 1), fill="#E5DFD3")

    # 字体配置
    f_pill = load_cjk_font(14, bold=True)
    f_title = load_cjk_font(36, bold=True)
    f_title_sm = load_cjk_font(30, bold=True)
    f_meta = load_cjk_font(18, bold=False)
    f_temp = load_cjk_font(26, bold=True)
    f_micro = load_cjk_font(13, bold=True)
    f_badge = load_cjk_font(14, bold=True)
    f_item_name = load_cjk_font(21, bold=True)
    f_swatch = load_cjk_font(16, bold=True)
    f_sub = load_cjk_font(15, bold=False)
    f_section = load_cjk_font(15, bold=True)
    f_highlight = load_cjk_font(18, bold=False)

    # 2. 顶部杂志风标题栏
    badge_text = "TODAY'S OOTD · PLAN A"
    badge_w = int(draw.textlength(badge_text, font=f_pill)) + 28
    draw.rounded_rectangle((38, 34, 38 + badge_w, 64), radius=15, fill="#0F172A")
    draw.text((52, 40), badge_text, font=f_pill, fill="#FFFFFF")

    title_text = str(plan_a.get("title", "今日清爽穿搭")).strip()
    title_font = f_title if draw.textlength(title_text, font=f_title) <= 520 else f_title_sm
    draw.text((38, 76), title_text, font=title_font, fill="#0F172A")

    right_date = f"{weather['date_cn']} {weather['weekday_cn']} · {weather['location']}"
    right_temp = (
        f"{fmt_num(weather['temp_min'])}° ~ {fmt_num(weather['temp_max'])}℃ · "
        f"{weather['weather_desc']}"
    )
    date_w = draw.textlength(right_date, font=f_meta)
    temp_w = draw.textlength(right_temp, font=f_temp)
    draw.text((922 - date_w, 38), right_date, font=f_meta, fill="#64748B")
    draw.text((922 - temp_w, 78), right_temp, font=f_temp, fill="#1E293B")

    draw.line((38, 144, 922, 144), fill="#E2DCD0", width=2)

    # 3. 左侧平铺穿搭主舞台（Flat-lay Board）
    board_x1, board_y1, board_x2, board_y2 = 38, 166, 568, 910
    draw.rounded_rectangle(
        (board_x1 + 2, board_y1 + 6, board_x2 + 2, board_y2 + 6),
        radius=24,
        fill="#E8E2D5",
    )
    draw.rounded_rectangle(
        (board_x1, board_y1, board_x2, board_y2),
        radius=24,
        fill="#FFFFFF",
        outline="#E6E0D4",
        width=2,
    )
    draw.text((board_x1 + 24, board_y1 + 20), "FLAT-LAY LOOKBOOK", font=f_micro, fill="#94A3B8")
    pieces_label = f"{len(item_ids)} PIECES"
    pieces_w = draw.textlength(pieces_label, font=f_micro)
    draw.text((board_x2 - 24 - pieces_w, board_y1 + 20), pieces_label, font=f_micro, fill="#94A3B8")

    # 按 外层 -> 中层/内搭 -> 下装 视觉顺序排布平铺坐标
    uppers = [iid for iid in item_ids if items_by_id[iid].get("layer") in ("外层", "中层", "内搭")]
    lowers = [iid for iid in item_ids if iid not in uppers]
    ordered_visual = uppers + lowers

    placements: list[tuple[str, int, int, int]] = []
    if len(uppers) == 2 and len(lowers) == 1:
        # 经典叠穿：左上外层外套 + 右上内搭上衣 + 中下下装
        placements = [
            (uppers[0], 48, 232, 276),
            (uppers[1], 300, 272, 256),
            (lowers[0], 135, 548, 336),
        ]
    elif len(uppers) == 1 and len(lowers) == 1:
        # 简约两件套：上中上衣 + 下中裤装
        placements = [
            (uppers[0], 135, 224, 336),
            (lowers[0], 135, 558, 336),
        ]
    elif len(ordered_visual) == 4:
        # 四件叠穿：2x2 均衡平铺
        coords = [(52, 240), (304, 240), (52, 546), (304, 546)]
        placements = [(iid, cx, cy, 248) for iid, (cx, cy) in zip(ordered_visual, coords)]
    else:
        # 通用自适应纵向/网格排布
        n_items = max(len(ordered_visual), 1)
        slot_h = 650 // n_items
        g_size = min(310, slot_h + 20)
        for idx, iid in enumerate(ordered_visual):
            gx = board_x1 + (board_x2 - board_x1 - g_size) // 2
            gy = 224 + idx * slot_h
            placements.append((iid, gx, gy, g_size))

    for iid, gx, gy, g_size in placements:
        svg_path = SVG_DIR / f"{iid}.svg"
        if not svg_path.exists():
            raise FileNotFoundError(
                f"未找到单品矢量图：{svg_path}，请先运行 scripts/generate_svgs.py 生成 SVG。"
            )
        garment_img = render_svg_to_image(svg_path, size=g_size)
        canvas.alpha_composite(garment_img, (gx, gy))

    # 4. 右侧单品标注与颜色色卡栏
    col_x1, col_x2 = 590, 922
    col_w = col_x2 - col_x1
    palette_box_h = 176
    palette_y1 = board_y2 - palette_box_h
    cards_avail_h = palette_y1 - 14 - board_y1

    n_cards = max(len(item_ids), 1)
    card_gap = 12
    card_h = min(176, (cards_avail_h - card_gap * (n_cards - 1)) // n_cards)

    for idx, iid in enumerate(item_ids):
        item = items_by_id[iid]
        cy1 = board_y1 + idx * (card_h + card_gap)
        cy2 = cy1 + card_h

        draw.rounded_rectangle(
            (col_x1 + 2, cy1 + 4, col_x2 + 2, cy2 + 4),
            radius=18,
            fill="#EAE4D8",
        )
        draw.rounded_rectangle(
            (col_x1, cy1, col_x2, cy2),
            radius=18,
            fill="#FFFFFF",
            outline="#E6E0D4",
            width=2,
        )

        # 第一行：层级标签 + 可选续穿标签 + 编号
        layer = item.get("layer", item.get("category", "单品"))
        bg_hex, fg_hex = LAYER_BADGE_STYLES.get(layer, ("#E2E8F0", "#334155"))
        lb_w = int(draw.textlength(layer, font=f_badge)) + 20
        draw.rounded_rectangle(
            (col_x1 + 18, cy1 + 16, col_x1 + 18 + lb_w, cy1 + 42),
            radius=8,
            fill=bg_hex,
        )
        draw.text((col_x1 + 28, cy1 + 19), layer, font=f_badge, fill=fg_hex)

        if iid in continue_map:
            cont_label = f"续穿·第{continue_map[iid]}天"
            cont_w = int(draw.textlength(cont_label, font=f_micro)) + 16
            cx_start = col_x1 + 18 + lb_w + 8
            draw.rounded_rectangle(
                (cx_start, cy1 + 17, cx_start + cont_w, cy1 + 41),
                radius=12,
                fill="#DCFCE7",
            )
            draw.text((cx_start + 8, cy1 + 20), cont_label, font=f_micro, fill="#15803D")

        id_w = draw.textlength(iid, font=f_micro)
        draw.text((col_x2 - 18 - id_w, cy1 + 21), iid, font=f_micro, fill="#94A3B8")

        # 第二行：单品名称（自动换行最多两行）
        name_lines = wrap_text(draw, item["name"], f_item_name, max_width=col_w - 36, max_lines=2)
        name_y = cy1 + 52
        for line in name_lines:
            draw.text((col_x1 + 18, name_y), line, font=f_item_name, fill="#0F172A")
            name_y += 28

        # 第三行：颜色色卡 + 颜色名 + 版型
        swatch_y = cy2 - 42
        draw_color_swatch(draw, col_x1 + 18, swatch_y, size=24, color_name=item.get("color", ""))
        color_text = str(item.get("color", ""))
        draw.text((col_x1 + 52, swatch_y + 1), color_text, font=f_swatch, fill="#334155")
        color_w = draw.textlength(color_text, font=f_swatch)
        fit_text = f"·  {item.get('fit', '')}"
        draw.text((col_x1 + 62 + color_w, swatch_y + 2), fit_text, font=f_sub, fill="#64748B")

    # 5. 右下角：今日主色卡 + 鞋履参考卡
    draw.rounded_rectangle(
        (col_x1 + 2, palette_y1 + 4, col_x2 + 2, board_y2 + 4),
        radius=18,
        fill="#EAE4D8",
    )
    draw.rounded_rectangle(
        (col_x1, palette_y1, col_x2, board_y2),
        radius=18,
        fill="#FFFFFF",
        outline="#E6E0D4",
        width=2,
    )
    draw.text((col_x1 + 18, palette_y1 + 14), "今日配色色卡", font=f_section, fill="#64748B")
    for idx, iid in enumerate(item_ids[:6]):
        dot_x = col_x1 + 18 + idx * 42
        draw_color_swatch(
            draw,
            dot_x,
            palette_y1 + 42,
            size=28,
            color_name=items_by_id[iid].get("color", ""),
            circle=True,
        )

    draw.line((col_x1 + 18, palette_y1 + 84, col_x2 - 18, palette_y1 + 84), fill="#EFECE4", width=2)
    draw.text((col_x1 + 18, palette_y1 + 94), "鞋履参考", font=f_section, fill="#64748B")
    shoe_text = str(plan_a.get("shoe_suggestion", "")).strip() or "简约百搭运动鞋或板鞋"
    shoe_lines = wrap_text(draw, shoe_text, f_sub, max_width=col_w - 36, max_lines=2)
    sy = palette_y1 + 120
    for line in shoe_lines:
        draw.text((col_x1 + 18, sy), line, font=f_sub, fill="#334155")
        sy += 23

    # 6. 底部搭配亮点横幅
    hl_y1, hl_y2 = 932, 1044
    draw.rounded_rectangle(
        (38, hl_y1, 922, hl_y2),
        radius=18,
        fill="#EFF6FF",
        outline="#DBEAFE",
        width=2,
    )
    draw.rounded_rectangle((54, hl_y1 + 18, 60, hl_y2 - 18), radius=3, fill="#2563EB")
    hl_text = str(plan_a.get("highlight", "")).strip()
    hl_lines = wrap_text(draw, hl_text, f_highlight, max_width=824, max_lines=2)
    title_y = hl_y1 + (24 if len(hl_lines) <= 1 else 16)
    draw.text((74, title_y), "搭配亮点", font=f_section, fill="#1D4ED8")
    hy = title_y + 30
    for line in hl_lines:
        draw.text((74, hy), line, font=f_highlight, fill="#1E293B")
        hy += 27

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(output_path, "PNG", optimize=True)
    return output_path


def esc(text: Any) -> str:
    """HTML 转义辅助函数。"""
    return html.escape(str(text or "").strip())


def render_plan_card(
    plan: dict[str, Any],
    items_by_id: dict[str, dict[str, Any]],
    is_primary: bool,
    continue_streak_map: dict[str, int] | None = None,
    outfit_image_url: str = "",
) -> str:
    """渲染 Plan A（高亮）或 Plan B（备选）移动端卡片。"""
    continue_map = continue_streak_map or {}
    if is_primary:
        card_border = "2px solid #2563eb"
        header_bg = "#eff6ff"
        header_border = "#dbeafe"
        badge_bg = "#2563eb"
        badge_text = "PLAN A · 今日主推"
        highlight_bg = "#f0f7ff"
        highlight_border = "#2563eb"
        highlight_label_color = "#1d4ed8"
    else:
        card_border = "1px solid #e2e8f0"
        header_bg = "#f8fafc"
        header_border = "#e2e8f0"
        badge_bg = "#475569"
        badge_text = "PLAN B · 备选方案"
        highlight_bg = "#f8fafc"
        highlight_border = "#64748b"
        highlight_label_color = "#334155"

    item_rows: list[str] = []
    for idx, item_id in enumerate(plan.get("item_ids", [])):
        item = items_by_id[item_id]
        layer = item.get("layer", item.get("category", "单品"))
        bg_color, fg_color = LAYER_BADGE_STYLES.get(layer, ("#e2e8f0", "#334155"))
        row_border = "border-top:1px dashed #e2e8f0;" if idx > 0 else ""

        meta_parts = [item.get("color", ""), item.get("fit", "")]
        if item.get("windproof"):
            meta_parts.append("防风")
        if item.get("waterproof"):
            meta_parts.append("防水")
        meta_text = " · ".join(p for p in meta_parts if p)

        continue_badge = ""
        if item_id in continue_map:
            next_day = continue_map[item_id]
            continue_badge = (
                f' <span style="display:inline-block;background-color:#dcfce7;color:#15803d;'
                f'font-size:10.5px;font-weight:700;padding:1px 6px;border-radius:999px;'
                f'margin-left:4px;vertical-align:middle;">续穿昨日 · 第{next_day}天</span>'
            )

        item_rows.append(
            f"""
            <tr>
              <td style="padding:9px 0;{row_border}width:46px;vertical-align:top;">
                <span style="display:inline-block;background-color:{bg_color};color:{fg_color};font-size:11px;font-weight:700;padding:2px 7px;border-radius:5px;line-height:1.4;white-space:nowrap;">{esc(layer)}</span>
              </td>
              <td style="padding:8px 0 8px 8px;{row_border}vertical-align:top;">
                <div style="font-size:15px;font-weight:600;color:#0f172a;line-height:1.35;">{esc(item['name'])}{continue_badge}</div>
                <div style="font-size:12px;color:#64748b;margin-top:2px;">{esc(meta_text)}</div>
              </td>
            </tr>
            """
        )

    layering_note = str(plan.get("layering_note", "")).strip()
    layering_block = (
        f"""
        <div style="margin-top:10px;padding:8px 10px;background-color:#f8fafc;border-radius:8px;font-size:12.5px;color:#334155;line-height:1.55;">
          <span style="font-weight:700;color:#0f172a;">穿脱方式：</span>{esc(layering_note)}
        </div>
        """
        if layering_note
        else ""
    )

    shoe_suggestion = str(plan.get("shoe_suggestion", "")).strip()
    shoe_block = (
        f"""
        <div style="margin-top:8px;padding:8px 10px;background-color:#f8fafc;border-radius:8px;font-size:12.5px;color:#475569;line-height:1.55;">
          <span style="font-weight:700;color:#0f172a;">鞋履参考：</span>{esc(shoe_suggestion)}
        </div>
        """
        if shoe_suggestion
        else ""
    )

    highlight = str(plan.get("highlight", "")).strip()
    highlight_block = (
        f"""
        <div style="margin-top:10px;padding:9px 11px;background-color:{highlight_bg};border-left:3px solid {highlight_border};border-radius:0 8px 8px 0;font-size:13px;color:#1e293b;line-height:1.6;">
          <span style="font-weight:700;color:{highlight_label_color};">搭配亮点：</span>{esc(highlight)}
        </div>
        """
        if highlight
        else ""
    )

    image_block = (
        f"""
        <div style="margin:6px 0 12px 0;">
          <img src="{esc(outfit_image_url)}" alt="今日穿搭拼图" style="width:100%;border-radius:12px;display:block;border:1px solid #e2e8f0;" />
        </div>
        """
        if is_primary and outfit_image_url
        else ""
    )

    return f"""
    <div style="background-color:#ffffff;border:{card_border};border-radius:14px;overflow:hidden;margin-bottom:14px;">
      <div style="background-color:{header_bg};padding:12px 16px;border-bottom:1px solid {header_border};">
        <div>
          <span style="display:inline-block;background-color:{badge_bg};color:#ffffff;font-size:11px;font-weight:700;letter-spacing:0.4px;padding:2px 9px;border-radius:999px;">{badge_text}</span>
        </div>
        <div style="font-size:16px;font-weight:700;color:#0f172a;margin-top:6px;line-height:1.35;">{esc(plan.get('title', ''))}</div>
      </div>
      <div style="padding:8px 16px 14px 16px;">
        {image_block}
        <table style="width:100%;border-collapse:collapse;">
          {''.join(item_rows)}
        </table>
        {layering_block}
        {shoe_block}
        {highlight_block}
      </div>
    </div>
    """


def render_wechat_html(
    weather: dict[str, Any],
    recommendation: dict[str, Any],
    items_by_id: dict[str, dict[str, Any]],
    continue_streak_map: dict[str, int] | None = None,
    outfit_image_url: str = "",
    fallback_notice: str = "",
) -> str:
    """渲染适合手机微信阅读的简洁 HTML 穿搭卡片。

    版块顺序：（可选兜底提示）-> 顶部天气概况 -> Plan A 高亮卡片 -> Plan B 卡片 -> 早中晚温度简表 -> 出门贴士
    """
    diff_bg = "#f59e0b" if weather["need_layering"] else "#475569"
    diff_text = f"温差 {fmt_num(weather['temp_diff'])}℃"

    rain_color = "#fde68a" if weather["precip_prob_max"] >= 30 else "#f8fafc"
    wind_color = "#fde68a" if weather["wind_speed_max"] >= 20.0 else "#f8fafc"

    slot_rows: list[str] = []
    for idx, slot in enumerate(weather["slots"]):
        border_top = "border-top:1px solid #f1f5f9;" if idx > 0 else ""
        slot_rows.append(
            f"""
            <tr>
              <td style="padding:9px 4px;{border_top}font-weight:600;color:#0f172a;text-align:left;white-space:nowrap;">{esc(slot['label'])}</td>
              <td style="padding:9px 4px;{border_top}color:#475569;text-align:center;">{esc(slot['weather_desc'])}</td>
              <td style="padding:9px 4px;{border_top}font-weight:700;color:#0f172a;text-align:right;white-space:nowrap;">{fmt_num(slot['temp'])}℃</td>
              <td style="padding:9px 4px;{border_top}color:#64748b;text-align:right;white-space:nowrap;">{fmt_num(slot['apparent_temp'])}℃</td>
            </tr>
            """
        )

    plan_a_html = render_plan_card(
        recommendation["plan_a"],
        items_by_id,
        is_primary=True,
        continue_streak_map=continue_streak_map,
        outfit_image_url=outfit_image_url,
    )
    plan_b_html = render_plan_card(
        recommendation["plan_b"],
        items_by_id,
        is_primary=False,
        continue_streak_map=continue_streak_map,
    )
    weather_summary = recommendation.get("weather_summary", "")
    tips = recommendation.get("tips", "")
    fallback_banner = (
        f"""
    <div style="background-color:#fff7ed;border:1px solid #fed7aa;color:#9a3412;font-size:12px;line-height:1.45;padding:7px 12px;border-radius:10px;margin-bottom:10px;text-align:center;">
      {esc(fallback_notice)}
    </div>
        """.strip()
        if fallback_notice
        else ""
    )

    return f"""
<div style="background-color:#f4f6f9;padding:12px 8px;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif;color:#1e293b;line-height:1.5;">
  <div style="max-width:520px;margin:0 auto;">
    {fallback_banner}

    <!-- 1. 顶部天气概况 -->
    <div style="background:linear-gradient(135deg,#0f172a 0%,#1e293b 60%,#334155 100%);background-color:#1e293b;color:#ffffff;border-radius:14px;padding:18px 16px 14px 16px;margin-bottom:14px;">
      <table style="width:100%;border-collapse:collapse;">
        <tr>
          <td style="font-size:13px;color:#cbd5e1;font-weight:500;">{esc(weather['location'])} · {esc(weather['date_cn'])} {esc(weather['weekday_cn'])}</td>
          <td style="text-align:right;">
            <span style="display:inline-block;background-color:rgba(255,255,255,0.16);color:#ffffff;font-size:12px;font-weight:600;padding:2px 10px;border-radius:999px;">{esc(weather['weather_desc'])}</span>
          </td>
        </tr>
      </table>

      <table style="width:100%;border-collapse:collapse;margin-top:10px;">
        <tr>
          <td style="font-size:28px;font-weight:800;letter-spacing:-0.5px;color:#ffffff;line-height:1.15;">
            {fmt_num(weather['temp_min'])}° ~ {fmt_num(weather['temp_max'])}℃
          </td>
          <td style="text-align:right;vertical-align:middle;">
            <span style="display:inline-block;background-color:{diff_bg};color:#ffffff;font-size:11.5px;font-weight:700;padding:3px 9px;border-radius:999px;">{esc(diff_text)}</span>
          </td>
        </tr>
      </table>

      <div style="margin-top:8px;font-size:13px;color:#cbd5e1;line-height:1.55;">
        {esc(weather_summary)}
      </div>

      <table style="width:100%;border-collapse:collapse;margin-top:12px;border-top:1px solid rgba(255,255,255,0.14);">
        <tr>
          <td style="width:50%;padding-top:10px;font-size:12px;color:#94a3b8;">
            最大风速
            <div style="font-size:14px;font-weight:700;color:{wind_color};margin-top:2px;">{fmt_num(weather['wind_speed_max'])} km/h（{weather['wind_level']}级）</div>
          </td>
          <td style="width:50%;padding-top:10px;font-size:12px;color:#94a3b8;border-left:1px solid rgba(255,255,255,0.14);padding-left:12px;">
            最大降水概率
            <div style="font-size:14px;font-weight:700;color:{rain_color};margin-top:2px;">{weather['precip_prob_max']}%</div>
          </td>
        </tr>
      </table>
    </div>

    <!-- 2. Plan A 高亮卡片 -->
    {plan_a_html}

    <!-- 3. Plan B 卡片 -->
    {plan_b_html}

    <!-- 4. 早中晚温度简表 -->
    <div style="background-color:#ffffff;border:1px solid #e2e8f0;border-radius:14px;padding:14px 16px;margin-bottom:14px;">
      <div style="font-size:14px;font-weight:700;color:#0f172a;margin-bottom:8px;">早中晚温度简表</div>
      <table style="width:100%;border-collapse:collapse;font-size:13px;">
        <thead>
          <tr>
            <th style="padding:6px 4px;font-size:11.5px;font-weight:600;color:#94a3b8;text-align:left;border-bottom:1px solid #e2e8f0;">时段</th>
            <th style="padding:6px 4px;font-size:11.5px;font-weight:600;color:#94a3b8;text-align:center;border-bottom:1px solid #e2e8f0;">天气</th>
            <th style="padding:6px 4px;font-size:11.5px;font-weight:600;color:#94a3b8;text-align:right;border-bottom:1px solid #e2e8f0;">气温</th>
            <th style="padding:6px 4px;font-size:11.5px;font-weight:600;color:#94a3b8;text-align:right;border-bottom:1px solid #e2e8f0;">体感</th>
          </tr>
        </thead>
        <tbody>
          {''.join(slot_rows)}
        </tbody>
      </table>
    </div>

    <!-- 5. 出门贴士 -->
    <div style="background-color:#fffbeb;border:1px solid #fde68a;border-left:4px solid #f59e0b;border-radius:12px;padding:12px 14px;">
      <div style="font-size:13px;font-weight:700;color:#92400e;margin-bottom:4px;">出门贴士</div>
      <div style="font-size:13.5px;color:#78350f;line-height:1.6;">{esc(tips)}</div>
    </div>

  </div>
</div>
""".strip()


def build_push_title(weather: dict[str, Any]) -> str:
    """构建简洁清晰的微信推送标题。"""
    return (
        f"{weather['date_cn']} {weather['location']}穿搭｜"
        f"{fmt_num(weather['temp_min'])}~{fmt_num(weather['temp_max'])}℃ {weather['weather_desc']}"
    )


def send_pushplus(token: str, title: str, html_content: str) -> None:
    """通过 PushPlus 发送 HTML 格式微信推送。"""
    payload = {
        "token": token,
        "title": title,
        "content": html_content,
        "template": "html",
    }
    resp = requests.post(PUSHPLUS_URL, json=payload, timeout=20)
    resp.raise_for_status()
    result = resp.json()
    if result.get("code") != 200:
        raise RuntimeError(
            f"PushPlus 推送失败：code={result.get('code')}, "
            f"msg={result.get('msg')}, data={result.get('data')}"
        )


def update_history(
    history: list[dict[str, Any]],
    today_str: str,
    plan_a_ids: list[str],
) -> list[dict[str, Any]]:
    """写入今日 Plan A 穿搭记录并只保留最近 14 天。"""
    today = date.fromisoformat(today_str)
    cutoff = today - timedelta(days=HISTORY_RETENTION_DAYS - 1)

    cleaned: list[dict[str, Any]] = []
    for entry in history:
        entry_date_str = str(entry.get("date", "")).strip()
        if entry_date_str == today_str:
            continue
        try:
            entry_date = date.fromisoformat(entry_date_str)
        except ValueError:
            continue
        if entry_date >= cutoff:
            cleaned.append(
                {
                    "date": entry_date_str,
                    "item_ids": list(entry.get("item_ids") or []),
                }
            )

    cleaned.append({"date": today_str, "item_ids": list(plan_a_ids)})
    cleaned.sort(key=lambda x: x["date"])
    cleaned = cleaned[-HISTORY_RETENTION_DAYS:]

    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(
        json.dumps(cleaned, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return cleaned


def save_push_payload(
    title: str,
    weather: dict[str, Any],
    recommendation: dict[str, Any],
    continue_streak_map: dict[str, int],
    used_model: str,
    payload_path: Path = PUSH_PAYLOAD_PATH,
) -> Path:
    """将待推送的标题与穿搭数据暂存到本地临时文件，供 --step push 阶段读取。"""
    fallback_notice = (
        LOCAL_FALLBACK_NOTICE if used_model == LOCAL_FALLBACK_MODEL_TAG else ""
    )
    payload = {
        "title": title,
        "weather": weather,
        "recommendation": recommendation,
        "continue_streak_map": continue_streak_map,
        "used_model": used_model,
        "fallback_notice": fallback_notice,
    }
    payload_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload_path


def load_push_payload(payload_path: Path = PUSH_PAYLOAD_PATH) -> dict[str, Any]:
    """读取 --step generate 暂存的推送负载数据。"""
    if not payload_path.exists():
        raise FileNotFoundError(
            f"未找到暂存的推送文件：{payload_path}。请先运行 `python scripts/daily_outfit.py --step generate`。"
        )
    data = json.loads(payload_path.read_text(encoding="utf-8"))
    for required_key in ("title", "weather", "recommendation"):
        if required_key not in data:
            raise ValueError(f"推送负载文件缺少必要字段：{required_key}")
    return data


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """解析可选命令行参数：支持 all（默认全流程）、generate 与 push 两阶段运行。"""
    parser = argparse.ArgumentParser(
        description="每日天气穿搭推荐、矢量图拼图合成与微信（PushPlus）自动推送脚本。"
    )
    parser.add_argument(
        "--step",
        choices=("all", "generate", "push"),
        default="all",
        help="执行阶段：all=本地一键全流程（默认），generate=抓取天气+AI生成+出图+写历史并暂存推送数据，push=读取暂存数据并推送微信。",
    )
    return parser.parse_args(argv)


def run_generate_stage(gemini_api_key: str, total_steps: int) -> dict[str, Any]:
    """执行前半段核心流程：抓天气 -> 读衣橱/历史 -> Gemini 生成 -> 合成 PNG 拼图。"""
    print(f"[1/{total_steps}] 正在获取 {LOCATION_NAME} 今日天气预报...")
    weather = fetch_weather()
    print(
        f"      {weather['date']} ({weather['weekday_cn']}) {weather['weather_desc']} "
        f"{fmt_num(weather['temp_min'])}~{fmt_num(weather['temp_max'])}℃，"
        f"风速 {fmt_num(weather['wind_speed_max'])} km/h，降水概率 {weather['precip_prob_max']}%"
    )

    print(f"[2/{total_steps}] 正在读取衣橱与近 {HISTORY_LOOKBACK_DAYS} 天历史记录...")
    available_items, items_by_id = load_wardrobe()
    history = load_history()
    wear_analysis = analyze_wear_history(
        history=history,
        today_str=weather["date"],
        items_by_id=items_by_id,
        days=HISTORY_LOOKBACK_DAYS,
    )
    print(
        f"      可用单品 {len(available_items)} 件，近 {HISTORY_LOOKBACK_DAYS} 天记录 "
        f"{len(wear_analysis['recent_records'])} 条，洗衣冷却/禁穿 {len(wear_analysis['blocked_ids'])} 件，"
        f"可续穿昨日 {len(wear_analysis['continue_yesterday_items'])} 件。"
    )

    candidate_models = resolve_gemini_models()
    print(f"[3/{total_steps}] 正在调用 Gemini 生成今日穿搭方案（候选顺序：{' -> '.join(candidate_models)}）...")
    recommendation, used_model = generate_outfit_recommendation(
        weather=weather,
        available_items=available_items,
        items_by_id=items_by_id,
        wear_analysis=wear_analysis,
        api_key=gemini_api_key,
    )
    plan_a_ids = recommendation["plan_a"]["item_ids"]
    plan_b_ids = recommendation["plan_b"]["item_ids"]
    plan_a_names = [items_by_id[iid]["name"] for iid in plan_a_ids]
    plan_b_names = [items_by_id[iid]["name"] for iid in plan_b_ids]
    print(f"      使用模型：{used_model}")
    print(f"      Plan A ({recommendation['plan_a'].get('title', '')}): {plan_a_ids} -> {plan_a_names}")
    print(f"      Plan B ({recommendation['plan_b'].get('title', '')}): {plan_b_ids} -> {plan_b_names}")

    print(f"[4/{total_steps}] 正在合成今日矢量图穿搭卡片（output/today_outfit.png）...")
    img_path = compose_outfit_image(
        weather=weather,
        recommendation=recommendation,
        items_by_id=items_by_id,
        continue_streak_map=wear_analysis["continue_streak_map"],
    )
    print(f"      拼图已生成：{img_path}")

    return {
        "weather": weather,
        "items_by_id": items_by_id,
        "history": history,
        "wear_analysis": wear_analysis,
        "recommendation": recommendation,
        "used_model": used_model,
        "title": build_push_title(weather),
    }


def run_push_from_payload(pushplus_token: str, outfit_image_url: str) -> None:
    """读取 .tmp_push_payload.json，嵌入 OUTFIT_IMAGE_URL 渲染 HTML 并推送微信。"""
    print(f"[1/2] 正在读取暂存推送数据（{PUSH_PAYLOAD_PATH.name}）并渲染微信卡片...")
    payload = load_push_payload()
    _, items_by_id = load_wardrobe()

    title = str(payload["title"])
    fallback_notice = str(payload.get("fallback_notice") or "").strip()
    if not fallback_notice and payload.get("used_model") == LOCAL_FALLBACK_MODEL_TAG:
        fallback_notice = LOCAL_FALLBACK_NOTICE
    html_content = render_wechat_html(
        weather=payload["weather"],
        recommendation=payload["recommendation"],
        items_by_id=items_by_id,
        continue_streak_map=payload.get("continue_streak_map") or {},
        outfit_image_url=outfit_image_url,
        fallback_notice=fallback_notice,
    )

    print("[2/2] 正在通过 PushPlus 推送至微信...")
    send_pushplus(pushplus_token, title, html_content)
    if outfit_image_url:
        print(f"      推送成功（已嵌入穿搭拼图）：{title}")
        print(f"      图片链接：{outfit_image_url}")
    else:
        print(f"      推送成功（纯文字卡片，未配置 OUTFIT_IMAGE_URL）：{title}")


def main(argv: list[str] | None = None) -> None:
    setup_stdio()
    args = parse_args(argv)

    if args.step == "generate":
        gemini_api_key, _, _ = load_environment(require_gemini=True, require_pushplus=False)
        ctx = run_generate_stage(gemini_api_key=gemini_api_key, total_steps=5)

        print("[5/5] 正在更新 data/history.json 并暂存推送数据...")
        plan_a_ids = ctx["recommendation"]["plan_a"]["item_ids"]
        updated_history = update_history(ctx["history"], ctx["weather"]["date"], plan_a_ids)
        payload_path = save_push_payload(
            title=ctx["title"],
            weather=ctx["weather"],
            recommendation=ctx["recommendation"],
            continue_streak_map=ctx["wear_analysis"]["continue_streak_map"],
            used_model=ctx["used_model"],
        )
        print(f"      历史记录已更新，当前共 {len(updated_history)} 条。")
        print(f"      推送暂存文件已写入：{payload_path}")
        return

    if args.step == "push":
        _, pushplus_token, outfit_image_url = load_environment(
            require_gemini=False,
            require_pushplus=True,
        )
        run_push_from_payload(pushplus_token=pushplus_token, outfit_image_url=outfit_image_url)
        return

    # 默认本地一键运行模式（不传 --step 或 --step all）
    gemini_api_key, pushplus_token, outfit_image_url = load_environment(
        require_gemini=True,
        require_pushplus=True,
    )
    ctx = run_generate_stage(gemini_api_key=gemini_api_key, total_steps=6)

    print("[5/6] 正在渲染卡片并推送至微信（PushPlus）...")
    fallback_notice = (
        LOCAL_FALLBACK_NOTICE if ctx["used_model"] == LOCAL_FALLBACK_MODEL_TAG else ""
    )
    html_content = render_wechat_html(
        weather=ctx["weather"],
        recommendation=ctx["recommendation"],
        items_by_id=ctx["items_by_id"],
        continue_streak_map=ctx["wear_analysis"]["continue_streak_map"],
        outfit_image_url=outfit_image_url,
        fallback_notice=fallback_notice,
    )
    send_pushplus(pushplus_token, ctx["title"], html_content)
    if outfit_image_url:
        print(f"      推送成功（已嵌入穿搭拼图）：{ctx['title']}")
    else:
        print(f"      推送成功（纯文字卡片，未配置 OUTFIT_IMAGE_URL）：{ctx['title']}")

    print("[6/6] 正在更新 data/history.json（保留近 14 天）...")
    plan_a_ids = ctx["recommendation"]["plan_a"]["item_ids"]
    updated_history = update_history(ctx["history"], ctx["weather"]["date"], plan_a_ids)
    print(f"      历史记录已更新，当前共 {len(updated_history)} 条。")


if __name__ == "__main__":
    main()
