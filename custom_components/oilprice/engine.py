"""发改委成品油调价日历与原油变化率测算引擎."""

from __future__ import annotations

import json
import logging
import math
import re
from datetime import date, datetime, timedelta
from typing import Any, Optional, Tuple

import aiohttp

_LOGGER = logging.getLogger(__name__)

# 发改委成品油调价日历（按调价日 24:00 生效时间）
CALENDAR_WINDOWS: list[str] = [
    # 2024年窗口
    "2024-01-03", "2024-01-17", "2024-01-31", "2024-02-19", "2024-03-04",
    "2024-03-18", "2024-04-01", "2024-04-16", "2024-04-29", "2024-05-15",
    "2024-05-29", "2024-06-13", "2024-06-27", "2024-07-11", "2024-07-25",
    "2024-08-08", "2024-08-22", "2024-09-05", "2024-09-20", "2024-10-10",
    "2024-10-23", "2024-11-06", "2024-11-20", "2024-12-04", "2024-12-18",
    # 2025年发改委官方窗口
    "2025-01-02", "2025-01-15", "2025-02-06", "2025-02-19", "2025-03-05",
    "2025-03-19", "2025-04-02", "2025-04-17", "2025-04-30", "2025-05-19",
    "2025-06-03", "2025-06-17", "2025-07-01", "2025-07-15", "2025-07-29",
    "2025-08-12", "2025-08-26", "2025-09-09", "2025-09-23", "2025-10-14",
    "2025-10-28", "2025-11-11", "2025-11-25", "2025-12-09", "2025-12-23",
    # 2026年窗口
    "2026-01-06", "2026-01-20", "2026-02-10", "2026-03-03", "2026-03-17",
    "2026-03-31", "2026-04-16", "2026-04-30", "2026-05-19", "2026-06-02",
    "2026-06-16", "2026-06-30", "2026-07-14", "2026-07-28", "2026-08-11",
    "2026-08-25", "2026-09-08", "2026-09-22", "2026-10-13", "2026-10-27",
    "2026-11-12", "2026-11-26", "2026-12-10", "2026-12-24",
    # 2027年预期窗口
    "2027-01-07", "2027-01-21", "2027-02-18", "2027-03-04", "2027-03-18",
    "2027-04-01", "2027-04-15", "2027-04-29", "2027-05-18", "2027-06-01",
    "2027-06-15", "2027-06-29", "2027-07-13", "2027-07-27", "2027-08-10",
    "2027-08-24", "2027-09-07", "2027-09-21", "2027-10-12", "2027-10-26",
    "2027-11-09", "2027-11-23", "2027-12-07", "2027-12-21",
]

# 新浪财经原油接口
SINA_REALTIME_URL = "https://hq.sinajs.cn/list=hf_OIL,hf_CL"
SINA_KLINE_URL_TEMPLATE = (
    "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var_{symbol}="
    "/GlobalFuturesService.getGlobalFuturesDailyKLine?symbol={symbol}"
)

# 汽油/柴油折算系数（按平均密度：92#约1379L/吨，95#约1355L/吨，0#柴油约1190L/吨）
DENSITY_GAS92 = 1379.0
DENSITY_GAS95 = 1355.0
DENSITY_DIE0 = 1190.0
# 国内成品油含固定消费税与加工成本，实际随国际原油波动的基准灵敏系数约 7500 元/吨
BASE_TON_PRICE = 7500.0


def get_adjustment_cycle(current_dt: Optional[datetime] = None) -> dict[str, Any]:
    """计算当前时间所处发改委调价周期、工作日进度及下次调价时间."""
    if current_dt is None:
        current_dt = datetime.now()

    today = current_dt.date()
    windows = sorted([datetime.strptime(w, "%Y-%m-%d").date() for w in CALENDAR_WINDOWS])

    # 如果当前日期超出内置日历，动态向后递推
    while windows[-1] < today:
        next_w = _estimate_next_window(windows[-1])
        windows.append(next_w)

    prev_window: Optional[date] = None
    next_window: Optional[date] = None

    for i, w in enumerate(windows):
        if w >= today:
            next_window = w
            prev_window = windows[i - 1] if i > 0 else (w - timedelta(days=14))
            break

    if next_window is None:
        prev_window = windows[-1]
        next_window = _estimate_next_window(prev_window)

    # 计算上一调价日到本次调价日之间所有的工作日（不含周末）
    workdays: list[date] = []
    day_cursor = prev_window + timedelta(days=1)
    while day_cursor <= next_window:
        # 周一至周五为工作日
        if day_cursor.weekday() < 5:
            workdays.append(day_cursor)
        day_cursor += timedelta(days=1)

    total_workdays = max(10, len(workdays))

    # 计算截至今日已完成的工作日
    passed_workdays = [d for d in workdays if d <= today]
    current_workday_num = len(passed_workdays)
    if current_workday_num < 1:
        current_workday_num = 1
    elif current_workday_num > 10:
        current_workday_num = 10

    days_remaining = (next_window - today).days

    # 格式化日期字符串
    next_adjust_time_str = f"{next_window.year}年{next_window.month}月{next_window.day}日 24:00"
    next_day = next_window + timedelta(days=1)
    next_adjust_date_str = f"{next_day.year}年{next_day.month}月{next_day.day}日0点"

    return {
        "prev_window": prev_window.strftime("%Y-%m-%d"),
        "next_window": next_window.strftime("%Y-%m-%d"),
        "current_date": today.strftime("%Y-%m-%d"),
        "workdays": [d.strftime("%Y-%m-%d") for d in workdays],
        "passed_workdays": [d.strftime("%Y-%m-%d") for d in passed_workdays],
        "current_workday": current_workday_num,
        "total_workdays": 10,
        "days_remaining": max(0, days_remaining),
        "time_str": next_adjust_time_str,
        "date_str": next_adjust_date_str,
    }


def _estimate_next_window(last_window: date) -> date:
    """按10个工作日向后推导下一个调价窗口日."""
    cursor = last_window + timedelta(days=1)
    workday_count = 0
    while workday_count < 10:
        if cursor.weekday() < 5:
            workday_count += 1
        if workday_count == 10:
            break
        cursor += timedelta(days=1)
    return cursor


async def async_fetch_crude_oil_history(
    session: aiohttp.ClientSession,
) -> Tuple[dict[str, float], dict[str, float]]:
    """从新浪财经抓取布伦特与WTI日K线收盘价历史."""
    headers = {
        "Referer": "https://finance.sina.com.cn",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    }

    async def _fetch_symbol(symbol: str) -> dict[str, float]:
        url = SINA_KLINE_URL_TEMPLATE.format(symbol=symbol)
        try:
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=6)) as resp:
                if resp.status == 200:
                    raw_bytes = await resp.read()
                    text = raw_bytes.decode("gbk", errors="replace")
                    match = re.search(r"\((.*)\);?", text)
                    if match:
                        data = json.loads(match.group(1))
                        return {item["date"]: float(item["close"]) for item in data if "date" in item and "close" in item}
        except Exception as err:
            _LOGGER.debug(f"Fetch crude symbol {symbol} failed: {err}")
        return {}

    brent_history = await _fetch_symbol("OIL")
    wti_history = await _fetch_symbol("CL")
    return brent_history, wti_history


async def async_fetch_crude_oil_realtime(
    session: aiohttp.ClientSession,
) -> dict[str, Any]:
    """从新浪财经抓取原油实时报价."""
    headers = {
        "Referer": "https://finance.sina.com.cn",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    }
    result = {"brent": 0.0, "wti": 0.0, "brent_change_pct": 0.0, "wti_change_pct": 0.0}
    try:
        async with session.get(SINA_REALTIME_URL, headers=headers, timeout=aiohttp.ClientTimeout(total=4)) as resp:
            if resp.status == 200:
                raw_bytes = await resp.read()
                text = raw_bytes.decode("gbk", errors="replace")
                for line in text.splitlines():
                    if "hf_OIL" in line:
                        parts = line.split("\"")[1].split(",")
                        if len(parts) > 1 and parts[0]:
                            result["brent"] = float(parts[0])
                    elif "hf_CL" in line:
                        parts = line.split("\"")[1].split(",")
                        if len(parts) > 1 and parts[0]:
                            result["wti"] = float(parts[0])
    except Exception as err:
        _LOGGER.debug(f"Fetch realtime crude failed: {err}")
    return result


def calculate_forecast(
    cycle_info: dict[str, Any],
    brent_history: dict[str, float],
    wti_history: dict[str, float],
    realtime_crude: Optional[dict[str, Any]] = None,
    last_adjusted_info: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """根据国际原油一揽子价格测算发改委原油变化率与预期调价幅度."""
    workday_num = cycle_info.get("current_workday", 1)
    prev_window = cycle_info.get("prev_window", "")
    current_date = cycle_info.get("current_date", "")

    # 计算共同日期交集并构建一揽子综合油价 (Brent 60% + WTI 40%)
    common_dates = sorted(set(brent_history.keys()) & set(wti_history.keys()))
    basket = {d: 0.6 * brent_history[d] + 0.4 * wti_history[d] for d in common_dates}

    prev_dates = [d for d in common_dates if d <= prev_window]
    curr_dates = [d for d in common_dates if prev_window < d <= current_date]

    rate = 0.0
    latest_brent = 0.0
    latest_wti = 0.0

    if len(prev_dates) >= 1 and len(curr_dates) >= 1:
        prev_10 = prev_dates[-10:]
        prev_avg = sum(basket[d] for d in prev_10) / len(prev_10)
        curr_avg = sum(basket[d] for d in curr_dates) / len(curr_dates)
        if prev_avg > 0:
            rate = (curr_avg - prev_avg) / prev_avg

        latest_date = curr_dates[-1]
        latest_brent = brent_history.get(latest_date, 0.0)
        latest_wti = wti_history.get(latest_date, 0.0)
    elif realtime_crude and realtime_crude.get("brent", 0) > 0 and realtime_crude.get("wti", 0) > 0:
        latest_brent = realtime_crude["brent"]
        latest_wti = realtime_crude["wti"]
        rate = 0.0
    else:
        rate = 0.0

    delta_ton = rate * BASE_TON_PRICE
    delta_gas92 = delta_ton / DENSITY_GAS92
    delta_gas95 = delta_ton / DENSITY_GAS95
    delta_die0 = delta_ton / DENSITY_DIE0

    # 搁浅判定：50元/吨门槛 (约每升 0.036~0.042 元)
    is_suspended = abs(delta_ton) < 50.0
    next_window = cycle_info.get("next_window", "")
    adjust_point_str = f"{next_window} 24点" if next_window else cycle_info.get("time_str", "")
    rate_sign = "+" if rate > 0 else ""
    rate_str = f"{rate_sign}{rate * 100:.2f}%"

    if is_suspended:
        trend = "搁浅"
        direction_text = "搁浅"
        forecast_change_str = "不作调整 (不足50元/吨)"
    elif delta_ton > 0:
        trend = "上调"
        direction_text = f"上调{abs(delta_gas92):.2f} 元/升"
        forecast_change_str = f"+{abs(delta_gas92):.2f} 元/升"
    else:
        trend = "下调"
        direction_text = f"下调{abs(delta_gas92):.2f} 元/升"
        forecast_change_str = f"-{abs(delta_gas92):.2f} 元/升"

    lines = [
        f"目前第{workday_num}/10个工作日，综合原油变化率：{rate_str}",
        f"预计下次调价 {adjust_point_str} 92#变动：{forecast_change_str}",
    ]

    if last_adjusted_info:
        l_date = last_adjusted_info.get("last_adjusted_date")
        l_val = last_adjusted_info.get("last_adjusted_gas92")
        if l_date and l_val is not None:
            try:
                flt = float(l_val)
                s = "+" if flt > 0 else ("-" if flt < 0 else "")
                lines.append(f"上期（{l_date}）92#变动：{s}{abs(flt):.2f} 元/升")
            except (ValueError, TypeError):
                lines.append(f"上期（{l_date}）92#变动：{l_val} 元/升")

    tips = "  \n".join(lines)

    return {
        "trend": trend,
        "tips": tips,
        "direction_text": direction_text,
        "rate_percent": round(rate * 100, 2),
        "forecast_delta_ton": round(delta_ton, 1),
        "forecast_gas92": round(delta_gas92, 2),
        "forecast_gas95": round(delta_gas95, 2),
        "forecast_die0": round(delta_die0, 2),
        "workday": f"{workday_num}/10",
        "brent_price": round(latest_brent, 2),
        "wti_price": round(latest_wti, 2),
        "time": cycle_info["time_str"],
        "next_adjust_date": cycle_info["date_str"],
    }
