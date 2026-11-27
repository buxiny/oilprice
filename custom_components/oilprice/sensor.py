"""Sensor platform for oilprice."""

from __future__ import annotations

from typing import Any, Optional

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_REGION
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .const import DOMAIN, ICON, SENSOR_STATE_KEYS, region_name
from .coordinator import OilPriceDataUpdateCoordinator

_ENTITY_META: dict[str, tuple[str, str]] = {
    "gas92": ("92#汽油", "mdi:gas-station"),
    "gas95": ("95#汽油", "mdi:gas-station"),
    "gas98": ("98#汽油", "mdi:gas-station"),
    "die0": ("0#柴油", "mdi:gas-station"),
    "time": ("下次调价", "mdi:clock-outline"),
    "tips": ("调价提示", "mdi:bullhorn-outline"),
    "trend": ("趋势", "mdi:trending-up"),
    "next_adjust_date": ("调价日期", "mdi:calendar-clock"),
    "workday": ("调价进度", "mdi:calendar-range"),
    "forecast_gas92": ("预计变动", "mdi:chart-line"),
    "last_adjusted_gas92": ("上期变动", "mdi:history"),
    "adjust_news": ("调价新闻", "mdi:newspaper-variant-outline"),
    "update_time": ("更新时间", "mdi:update"),
    "friendly_name": ("地区名称", "mdi:map-marker"),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up oilprice sensors from config entry."""
    coordinator: OilPriceDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id][
        "coordinator"
    ]

    async_add_entities(
        [OilPriceFieldSensor(entry, coordinator, field_key) for field_key in SENSOR_STATE_KEYS]
    )


class OilPriceFieldSensor(CoordinatorEntity[OilPriceDataUpdateCoordinator], SensorEntity):
    """One sensor entity per oilprice field."""

    _attr_has_entity_name = False

    def __init__(
        self,
        entry: ConfigEntry,
        coordinator: OilPriceDataUpdateCoordinator,
        field_key: str,
    ) -> None:
        """Initialize field sensor."""
        super().__init__(coordinator)

        self._field_key = field_key
        self._region = entry.data[CONF_REGION]
        self._region_name = region_name(self._region)
        self._region_slug = slugify(self._region_name)

        field_name, icon = _ENTITY_META[field_key]
        self._attr_icon = icon if field_key != "gas92" else ICON

        self._attr_unique_id = f"{entry.entry_id}_{field_key}"
        self._attr_object_id = f"you_jie_{self._region_slug}_{field_key}"
        self._attr_name = f"油价-{self._region_name}-{field_name}"

    @property
    def native_value(self) -> Optional[str]:
        """Return the current field value."""
        if self._field_key == "friendly_name":
            return f"油价-{self._region_name}"

        data: dict[str, Any] = self.coordinator.data or {}

        if self._field_key == "workday":
            w = data.get("workday")
            r = data.get("rate_percent")
            if w is not None:
                return f"第{w}个工作日（变化率 {r:+.2f}%）" if r is not None else f"第{w}个工作日"
            return None

        if self._field_key == "forecast_gas92":
            trend = data.get("trend")
            if trend == "搁浅":
                return "不作调整（不足50元/吨）"
            v = data.get("forecast_gas92")
            if v is not None:
                try:
                    flt = float(v)
                    s = "+" if flt > 0 else ""
                    return f"{s}{flt:.2f} 元/升"
                except (ValueError, TypeError):
                    return f"{v} 元/升"
            return None

        if self._field_key == "last_adjusted_gas92":
            v = data.get("last_adjusted_gas92")
            d = data.get("last_adjusted_date")
            if v is not None:
                try:
                    flt = float(v)
                    s = "+" if flt > 0 else ""
                    val_str = f"{s}{flt:.2f} 元/升"
                except (ValueError, TypeError):
                    val_str = f"{v} 元/升"
                return f"{val_str}（{d}）" if d else val_str
            return None

        value = data.get(self._field_key)
        if value is None:
            if self._field_key == "trend":
                return "统计中"
            return None
        text = str(value)
        if len(text) > 255:
            return text[:252] + "..."
        return text

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the state attributes."""
        data: dict[str, Any] = self.coordinator.data or {}
        attrs: dict[str, Any] = {
            "region": data.get("region"),
            "region_name": data.get("region_name"),
            "update_time": data.get("update_time"),
        }
        # 为调价提示、趋势、调价时间、调价新闻等实体附加发改委预测与媒体新闻指标
        if self._field_key in ("tips", "trend", "time", "gas92", "adjust_news"):
            for attr_key in (
                "workday",
                "rate_percent",
                "forecast_delta_ton",
                "forecast_gas92",
                "forecast_gas95",
                "forecast_die0",
                "brent_price",
                "wti_price",
                "last_adjusted_gas92",
                "last_adjusted_gas95",
                "last_adjusted_die0",
                "last_adjusted_date",
                "adjust_news_full",
                "is_final_days",
            ):
                if attr_key in data and data[attr_key] is not None:
                    attrs[attr_key] = data[attr_key]
        return attrs

    @property
    def device_info(self) -> DeviceInfo:
        """Return device metadata for grouping entities on one device page."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._region)},
            name=f"油价-{self._region_name}",
            manufacturer="buxiny",
            model="Oil Price NDRC Engine",
        )
