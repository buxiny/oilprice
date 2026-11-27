"""API helpers for the oilprice integration."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta
from typing import Any, Optional, Tuple

import aiohttp
from aiohttp import ClientError
from bs4 import BeautifulSoup
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .const import region_name
from .engine import (
    async_fetch_crude_oil_history,
    async_fetch_crude_oil_realtime,
    calculate_forecast,
    get_adjustment_cycle,
)

_LOGGER = logging.getLogger(__name__)

_BASE_URL = "http://www.huangjinjiage.cn/oil/{region}.html"
EASTMONEY_OIL_API = (
    "https://datacenter-web.eastmoney.com/api/data/v1/get?"
    "reportName=RPTA_WEB_YJ_JH&columns=ALL&sortColumns=DIM_DATE&sortTypes=-1&pageSize=35"
)
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    )
}


class OilPriceApiError(Exception):
    """Base API error."""


class OilPriceCannotConnectError(OilPriceApiError):
    """Raised when remote endpoint cannot be reached."""


class OilPriceInvalidRegionError(OilPriceApiError):
    """Raised when region is invalid or unsupported."""


async def async_fetch_oilprice(hass, region: str) -> dict[str, Any]:
    """Fetch and parse oil price information for a region with NDRC forecast engine."""
    session = async_get_clientsession(hass)
    target_region_name = region_name(region)

    # 1. 首先请求基础数据端点以验证连通性并解析基础油价与备选提示
    try:
        async with session.get(_BASE_URL.format(region=region), headers=_HEADERS) as response:
            if response.status >= 400:
                raise OilPriceCannotConnectError
            raw_bytes = await response.read()
            text = _decode_page(raw_bytes)
    except ClientError as err:
        raise OilPriceCannotConnectError from err

    soup = BeautifulSoup(text, "html.parser")
    normalized_text = _normalize_text(soup.get_text("\n", strip=True))

    table_prices = _extract_prices_from_tables(soup)
    parsed_prices = _extract_prices_by_section(normalized_text)
    gas92 = _pick_price(table_prices.get("gas92"), parsed_prices.get("gas92"))
    gas95 = _pick_price(table_prices.get("gas95"), parsed_prices.get("gas95"))
    gas98 = _pick_price(table_prices.get("gas98"), parsed_prices.get("gas98"))
    die0 = _pick_price(table_prices.get("die0"), parsed_prices.get("die0"))

    time_text, tips_text = _extract_notice_fields(soup, normalized_text)
    raw_media_tips = tips_text
    trend_text = _extract_trend_text(tips_text)
    next_adjust_date = _extract_next_adjust_date_text(time_text)

    # 如果页面没有提取出任何有效油价，判定为无效地区
    if not any([gas92, gas95, gas98, die0, time_text, tips_text]):
        raise OilPriceInvalidRegionError

    # 2. 尝试从东方财富权威数据中心获取官方各省最新基准价
    eastmoney_prices = await _fetch_prices_from_eastmoney(session, target_region_name)
    last_adj_info: dict[str, Any] = {}
    if eastmoney_prices:
        if eastmoney_prices.get("gas92"):
            gas92 = eastmoney_prices["gas92"]
        if eastmoney_prices.get("gas95"):
            gas95 = eastmoney_prices["gas95"]
        if eastmoney_prices.get("gas98"):
            gas98 = eastmoney_prices["gas98"]
        if eastmoney_prices.get("die0"):
            die0 = eastmoney_prices["die0"]
        last_adj_info = {
            "last_adjusted_gas92": eastmoney_prices.get("last_adjusted_gas92"),
            "last_adjusted_gas95": eastmoney_prices.get("last_adjusted_gas95"),
            "last_adjusted_die0": eastmoney_prices.get("last_adjusted_die0"),
            "last_adjusted_date": eastmoney_prices.get("last_adjusted_date"),
        }

    # 3. 发改委调价日历与国际原油测算引擎
    now = dt_util.now()
    cycle_info = get_adjustment_cycle(now)
    forecast_extra: dict[str, Any] = {}

    try:
        brent_hist, wti_hist = await async_fetch_crude_oil_history(session)
        realtime_crude = await async_fetch_crude_oil_realtime(session)
        forecast = calculate_forecast(
            cycle_info, brent_hist, wti_hist, realtime_crude, last_adjusted_info=last_adj_info
        )

        # 只要测算引擎有有效数据输入，就优先采用发改委科学计算的预测和时间
        if brent_hist and wti_hist:
            time_text = forecast["time"]
            tips_text = forecast["tips"]
            trend_text = forecast["trend"]
            next_adjust_date = forecast["next_adjust_date"]
            forecast_extra = {
                "workday": forecast.get("workday"),
                "rate_percent": forecast.get("rate_percent"),
                "forecast_delta_ton": forecast.get("forecast_delta_ton"),
                "forecast_gas92": forecast.get("forecast_gas92"),
                "forecast_gas95": forecast.get("forecast_gas95"),
                "forecast_die0": forecast.get("forecast_die0"),
                "brent_price": forecast.get("brent_price"),
                "wti_price": forecast.get("wti_price"),
            }
    except Exception as err:
        _LOGGER.debug(f"NDRC engine forecast fetch skipped or failed: {err}")

    media_news_info = _extract_media_news(soup, raw_media_tips, cycle_info)

    update_time = now.strftime("%Y-%m-%d %H:%M:%S")
    state = gas92 or time_text or "unknown"

    result: dict[str, Any] = {
        "state": state,
        "gas92": gas92,
        "gas95": gas95,
        "gas98": gas98,
        "die0": die0,
        "time": time_text,
        "tips": tips_text,
        "trend": trend_text,
        "next_adjust_date": next_adjust_date,
        "adjust_news": media_news_info["summary"],
        "adjust_news_full": media_news_info["full_news"],
        "is_final_days": media_news_info["is_final_days"],
        "update_time": update_time,
        "region": region,
        "region_name": target_region_name,
    }
    result.update(last_adj_info)
    result.update(forecast_extra)

    return result


async def _fetch_prices_from_eastmoney(
    session: aiohttp.ClientSession, region_cn: str
) -> Optional[dict[str, Any]]:
    """从东方财富数据中心获取官方各省最新油价."""
    try:
        async with session.get(EASTMONEY_OIL_API, headers=_HEADERS, timeout=aiohttp.ClientTimeout(total=4)) as resp:
            if resp.status != 200:
                return None
            raw_data = await resp.json(content_type=None)
            items = raw_data.get("result", {}).get("data", [])
            for item in items:
                city = item.get("CITYNAME", "")
                if city == region_cn or city in region_cn or region_cn in city:
                    def _fmt(val):
                        if val is None or val == "" or val == "-":
                            return None
                        return f"{float(val):.2f}"

                    return {
                        "gas92": _fmt(item.get("V92")),
                        "gas95": _fmt(item.get("V95")),
                        "gas98": _fmt(item.get("V98")),
                        "die0": _fmt(item.get("V0")),
                        "last_adjusted_gas92": item.get("ZDE92"),
                        "last_adjusted_gas95": item.get("ZDE95"),
                        "last_adjusted_die0": item.get("ZDE0"),
                        "last_adjusted_date": str(item.get("DIM_DATE", ""))[:10],
                    }
    except Exception as err:
        _LOGGER.debug(f"Fetch eastmoney failed: {err}")
    return None


def _extract_notice_fields(
    soup: BeautifulSoup, page_text: str
) -> Tuple[Optional[str], Optional[str]]:
    """Extract notice time and tips from page text."""
    time_text = _extract_time_text(page_text)
    tip_text = _extract_tips_text(soup)
    return time_text, tip_text


def _normalize_text(text: str) -> str:
    """Normalize whitespace for predictable regex parsing."""
    return re.sub(r"\s+", " ", text).strip()


def _decode_page(raw_bytes: bytes) -> str:
    """Decode source page with fallback charsets used by Chinese websites."""
    for encoding in ("utf-8", "gb18030", "gbk"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="ignore")


def _extract_prices_by_section(page_text: str) -> dict[str, Optional[str]]:
    """Extract fuel prices from ordered gasoline/diesel sections."""
    values = {"gas92": None, "gas95": None, "gas98": None, "die0": None}

    gasoline_match = re.search(
        r"今日汽油价格[（(]元/升[）)](.*?)今日柴油价格[（(]元/升[）)]",
        page_text,
    )
    if gasoline_match is not None:
        gasoline_prices = _extract_price_tokens(gasoline_match.group(1))
        if len(gasoline_prices) >= 4:
            values["gas92"] = _none_if_dash(gasoline_prices[1])
            values["gas95"] = _none_if_dash(gasoline_prices[2])
            values["gas98"] = _none_if_dash(gasoline_prices[3])

    diesel_match = re.search(
        r"今日柴油价格[（(]元/升[）)](.*?)(?:油价调整最新消息|今日油价最新消息|$)",
        page_text,
    )
    if diesel_match is not None:
        diesel_prices = _extract_price_tokens(diesel_match.group(1))
        if diesel_prices:
            values["die0"] = _none_if_dash(diesel_prices[0])

    return values


def _extract_prices_from_tables(soup: BeautifulSoup) -> dict[str, Optional[str]]:
    """Extract prices from table.bx layout."""
    values = {"gas92": None, "gas95": None, "gas98": None, "die0": None}

    for table in soup.select("table.bx"):
        table_prices = _extract_prices_from_table_first_data_row(table)
        if any(table_prices.values()):
            for key, value in table_prices.items():
                if values[key] is None and value is not None:
                    values[key] = value
            continue

        header_cells = table.select("tbody tr:nth-of-type(1) th, tbody tr:nth-of-type(1) td")
        value_cells = table.select("tbody tr:nth-of-type(2) td, tbody tr:nth-of-type(2) th")
        if not header_cells or not value_cells:
            continue

        for index, header_cell in enumerate(header_cells):
            if index >= len(value_cells):
                continue

            header_text = _normalize_text(header_cell.get_text(" ", strip=True))
            value_text = _normalize_text(value_cells[index].get_text(" ", strip=True))
            value = _normalize_price_value(value_text)

            if "92" in header_text and "汽油" in header_text:
                values["gas92"] = value
            elif "95" in header_text and "汽油" in header_text:
                values["gas95"] = value
            elif "98" in header_text and "汽油" in header_text:
                values["gas98"] = value
            elif header_text.startswith("0") and "柴油" in header_text:
                values["die0"] = value

    return values


def _extract_prices_from_table_first_data_row(table) -> dict[str, Optional[str]]:
    """Extract prices from the first data row after a matching header row."""
    values = {"gas92": None, "gas95": None, "gas98": None, "die0": None}
    rows = table.select("tbody tr")
    if len(rows) < 2:
        return values

    for header_row_index, row in enumerate(rows[:-1]):
        cells = row.select("td, th")
        if not cells:
            continue

        header_texts = [_normalize_text(cell.get_text(" ", strip=True)) for cell in cells]
        has_target_header = any(
            ("92" in text and "汽油" in text)
            or ("95" in text and "汽油" in text)
            or ("98" in text and "汽油" in text)
            or (text.startswith("0") and "柴油" in text)
            for text in header_texts
        )
        if not has_target_header:
            continue

        header_cells = rows[header_row_index].select("td, th")
        first_data_cells = []
        for candidate_row in rows[header_row_index + 1 :]:
            candidate_cells = candidate_row.select("td, th")
            if not candidate_cells:
                continue
            candidate_texts = [
                _normalize_text(cell.get_text(" ", strip=True)) for cell in candidate_cells
            ]
            if any(_normalize_price_value(text) is not None for text in candidate_texts):
                first_data_cells = candidate_cells
                break

        if not first_data_cells:
            continue

        for index, header_cell in enumerate(header_cells):
            if index >= len(first_data_cells):
                continue
            header_text = _normalize_text(header_cell.get_text(" ", strip=True))
            value_text = _normalize_text(first_data_cells[index].get_text(" ", strip=True))
            value = _normalize_price_value(value_text)

            if "92" in header_text and "汽油" in header_text:
                values["gas92"] = value
            elif "95" in header_text and "汽油" in header_text:
                values["gas95"] = value
            elif "98" in header_text and "汽油" in header_text:
                values["gas98"] = value
            elif header_text.startswith("0") and "柴油" in header_text:
                values["die0"] = value

        if any(values.values()):
            break

    return values


def _extract_price_tokens(text: str) -> list[str]:
    """Return ordered price-like tokens (decimal or standalone dash)."""
    return re.findall(r"\d+\.\d+|(?<!\d)-(?=\s|$)", text)


def _none_if_dash(value: str) -> Optional[str]:
    """Convert placeholder dash to None."""
    return None if value == "-" else value


def _normalize_price_value(value: str) -> Optional[str]:
    """Normalize table price cell value."""
    if not value or value == "-":
        return None
    if re.fullmatch(r"\d+\.\d+", value) is None:
        return None
    return value


def _pick_price(primary: Optional[str], fallback: Optional[str]) -> Optional[str]:
    """Pick primary parsed value, otherwise fallback value."""
    return primary if primary is not None else fallback


def _extract_time_text(page_text: str) -> Optional[str]:
    """Extract next adjustment time sentence."""
    match = re.search(r"(油价下次调价时间[为:：]?[^；。\n]+)", page_text)
    if match is not None:
        return match.group(1).strip()
    match = re.search(r"(下次国内成品油价调整窗口时间为[^；。\n]+)", page_text)
    if match is not None:
        return match.group(1).strip()
    return None


def _extract_media_news(
    soup: BeautifulSoup,
    raw_media_tips: Optional[str],
    cycle_info: dict[str, Any],
) -> dict[str, Any]:
    """从网页中提取最新媒体调价新闻，生成适配HA实体长度限制的摘要与完整正文."""
    current_workday = int(cycle_info.get("current_workday", 1) or 1)
    days_remaining = int(cycle_info.get("days_remaining", 99) or 99)
    is_final_days = current_workday >= 9 or days_remaining <= 2

    candidates: list[str] = []
    if raw_media_tips:
        candidates.append(_normalize_text(raw_media_tips))

    # 额外收集页面中带具体调价幅度的简短新闻条目（例如“11月26日油价调整最新消息：92号汽油下跌0.35元/升...”）
    for tag in soup.find_all(["p", "div", "li"]):
        t = _normalize_text(tag.get_text(" ", strip=True))
        if not t or len(t) > 400 or len(t) < 20 or t.startswith("当前位置"):
            continue
        if any(k in t for k in ("油价调整最新消息", "今日油价最新消息", "今日油价涨跌最新消息")):
            if any(k in t for k in ("元/升", "元/吨", "上涨", "下跌", "上调", "下调", "搁浅")):
                if t not in candidates:
                    candidates.append(t)

    full_news = " | ".join(candidates[:3]) if candidates else ""
    primary_news = candidates[0] if candidates else ""

    if not primary_news:
        return {
            "summary": "暂无最新媒体调价消息",
            "full_news": "",
            "is_final_days": is_final_days,
        }

    # 从长新闻中提炼核心调价信息（日期 + 预计/实际涨跌幅度），去掉冗余国际油价长句
    summary = _summarize_media_news(primary_news, candidates)
    if is_final_days:
        summary = f"【临近调价】{summary}"

    # Home Assistant Sensor state 上限为 255 字符
    if len(summary) > 250:
        summary = summary[:247].rstrip("，,；; ") + "..."

    return {
        "summary": summary,
        "full_news": full_news,
        "is_final_days": is_final_days,
    }


def _summarize_media_news(primary_news: str, candidates: list[str]) -> str:
    """将媒体长新闻精简为包含日期与调价幅度的核心摘要."""
    # 若存在简短直接的调价消息（如“11月26日油价调整最新消息：92号汽油下跌0.35元/升...”），优先提取日期+核心幅度
    date_prefix = ""
    date_match = re.search(r"(\d{4}年)?(\d{1,2}月\d{1,2}日)", primary_news)
    if date_match:
        date_prefix = date_match.group(0)

    # 优先匹配“根据国家对油价的调控...”或“经过X个工作日统计...”后的实质调价幅度
    core_match = re.search(
        r"(?:根据国家[^，,]{0,20}[，,]\s*|经过\d+个工作日统计[，,]\s*|油价调整最新消息[：:]\s*)(.+)",
        primary_news,
    )
    if core_match:
        core_text = core_match.group(1).strip()
        # 去掉末尾冗长的“下次国内成品油价调整窗口时间为...”
        core_text = re.sub(r"[，,]?\s*下次国内成品油价调整窗口时间为.*$", "", core_text).strip("，,。. ")
        if core_text:
            return f"{date_prefix}：{core_text}" if date_prefix else core_text

    # 若候选列表中有一条简短精准的新闻（含元/升或元/吨且长度<=120）
    for item in candidates:
        if len(item) <= 120 and ("元/升" in item or "元/吨" in item):
            return item

    return primary_news


def _extract_tips_text(soup: BeautifulSoup) -> Optional[str]:
    """Extract latest trend tip text from news paragraphs."""
    keywords = ["今日油价最新消息", "油价调整最新消息"]
    for p in soup.find_all("p"):
        p_text = _normalize_text(p.get_text(" ", strip=True))
        if not p_text:
            continue
        for keyword in keywords:
            if keyword in p_text:
                return p_text

    page_lines = [_normalize_text(line) for line in soup.stripped_strings]
    page_lines = [line for line in page_lines if line]
    for line in page_lines:
        if "今日油价最新消息" in line:
            return line
    for line in page_lines:
        if "油价调整最新消息" in line:
            return line
    return None


def _extract_trend_text(tips_text: Optional[str]) -> Optional[str]:
    """Extract adjustment trend from the forecast segment in tips text."""
    if not tips_text:
        return None

    normalized = _normalize_text(tips_text)
    cycle_match = re.search(
        r"新一轮\d+个工作日统计周期[^。；]{0,120}(?:预计|预期|预测)[^。；]{0,20}油价[^。；，]{0,30}(上涨|上调|上升|下调|下跌|下降|搁浅|不作调整|不做调整|维持)",
        normalized,
    )
    if cycle_match is not None:
        trend = _normalize_trend_token(cycle_match.group(1))
        if trend is not None:
            return trend

    forecast_patterns = (
        r"(?:预计|预期|预测)[^。；，]{0,20}油价[^。；，]{0,30}(上涨|上调|上升|下调|下跌|下降|搁浅|不作调整|不做调整|维持)",
    )
    for pattern in forecast_patterns:
        match = re.search(pattern, normalized)
        if match is not None:
            trend = _normalize_trend_token(match.group(1))
            if trend is not None:
                return trend

    settle_match = re.search(
        r"(?:今晚|本次|本轮)?[^。；，]{0,12}(?:汽油|柴油)[^。；，]{0,30}(上涨|上调|上升|下调|下跌|下降|搁浅|不作调整|不做调整|维持)",
        normalized,
    )
    if settle_match is not None:
        trend = _normalize_trend_token(settle_match.group(1))
        if trend is not None:
            return trend

    fallback_patterns = (
        r"调价[^。；，]{0,30}(上涨|上调|上升|下调|下跌|下降|搁浅|不作调整|不做调整|维持)",
        r"窗口时间[^。；，]{0,30}(上涨|上调|上升|下调|下跌|下降|搁浅|不作调整|不做调整|维持)",
    )
    for pattern in fallback_patterns:
        match = re.search(pattern, normalized)
        if match is not None:
            trend = _normalize_trend_token(match.group(1))
            if trend is not None:
                return trend

    return None


def _normalize_trend_token(token: str) -> Optional[str]:
    """Normalize trend wording to canonical values."""
    if token in ("下调", "下跌", "下降"):
        return "下调"
    if token in ("搁浅", "不作调整", "不做调整", "维持"):
        return "搁浅"
    if token in ("上调", "上涨", "上升"):
        return "上涨"
    return None


def _extract_next_adjust_date_text(time_text: Optional[str]) -> Optional[str]:
    """Extract concise next adjustment date text from the full time sentence."""
    if not time_text:
        return None

    match = re.search(
        r"(\d{4}年\d{1,2}月\d{1,2}日)\s*(?:([0-2]?\d)[:：](\d{2})|([0-2]?\d)点)?",
        time_text,
    )
    if match is None:
        return None

    date_part = match.group(1)
    hour_minute_hour = match.group(2)
    hour_minute_minute = match.group(3)
    hour_dot = match.group(4)

    if hour_minute_hour is not None:
        hour_text = hour_minute_hour
        minute_text = hour_minute_minute or "00"
    else:
        hour_text = hour_dot or "0"
        minute_text = "00"

    date_match = re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日", date_part)
    if date_match is None:
        return None
    year = int(date_match.group(1))
    month = int(date_match.group(2))
    day = int(date_match.group(3))

    if hour_text == "24" and minute_text == "00":
        date_obj = datetime(year, month, day) + timedelta(days=1)
        year, month, day = date_obj.year, date_obj.month, date_obj.day
        hour_text = "0"

    date_part = f"{year}年{month}月{day}日"
    if minute_text == "00":
        return f"{date_part}{int(hour_text)}点"
    return f"{date_part}{int(hour_text)}:{minute_text}"
