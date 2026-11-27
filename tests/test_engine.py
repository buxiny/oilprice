"""Tests for the NDRC oil price engine."""

import importlib.util
import sys
import types
import unittest
from datetime import datetime
from pathlib import Path


def _load_engine_module():
    """Load engine.py directly without requiring homeassistant installed."""
    if "aiohttp" not in sys.modules:
        aiohttp_mod = types.ModuleType("aiohttp")

        class ClientError(Exception):
            """Stub aiohttp client error."""

        aiohttp_mod.ClientError = ClientError
        sys.modules["aiohttp"] = aiohttp_mod
    engine_path = Path(__file__).resolve().parents[1] / "custom_components" / "oilprice" / "engine.py"
    spec = importlib.util.spec_from_file_location("oilprice_engine_test", engine_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_engine = _load_engine_module()
get_adjustment_cycle = _engine.get_adjustment_cycle
calculate_forecast = _engine.calculate_forecast
_estimate_next_window = _engine._estimate_next_window


class TestOilPriceEngine(unittest.TestCase):
    """Test NDRC engine logic."""

    def test_adjustment_cycle_2026_november(self):
        """测试 2026年11月23日 处于调价周期时的计算."""
        dt = datetime(2026, 11, 23, 10, 0, 0)
        cycle = get_adjustment_cycle(dt)

        self.assertEqual(cycle["prev_window"], "2026-11-12")
        self.assertEqual(cycle["next_window"], "2026-11-26")
        self.assertEqual(cycle["time_str"], "2026年11月26日 24:00")
        self.assertEqual(cycle["date_str"], "2026年11月27日0点")
        self.assertGreaterEqual(cycle["current_workday"], 6)
        self.assertLessEqual(cycle["current_workday"], 10)

    def test_adjustment_cycle_dynamic_fallback(self):
        """测试超出预设日历年份时的向后推导."""
        dt = datetime(2028, 5, 20)
        cycle = get_adjustment_cycle(dt)
        self.assertIsNotNone(cycle["next_window"])
        self.assertGreaterEqual(cycle["next_window"], "2028-05-20")

    def test_calculate_forecast_suspended(self):
        """测试波动小于50元/吨时的搁浅机制."""
        cycle_info = {
            "current_workday": 5,
            "prev_window": "2026-11-12",
            "current_date": "2026-11-18",
            "time_str": "2026年11月26日 24:00",
            "date_str": "2026年11月27日0点",
        }
        # 变动极小 (< 0.5%)
        brent_hist = {
            "2026-11-10": 80.0,
            "2026-11-11": 80.0,
            "2026-11-12": 80.0,
            "2026-11-16": 80.2,
            "2026-11-17": 80.1,
            "2026-11-18": 80.2,
        }
        wti_hist = {
            "2026-11-10": 75.0,
            "2026-11-11": 75.0,
            "2026-11-12": 75.0,
            "2026-11-16": 75.1,
            "2026-11-17": 75.2,
            "2026-11-18": 75.1,
        }
        forecast = calculate_forecast(cycle_info, brent_hist, wti_hist)
        self.assertEqual(forecast["trend"], "搁浅")
        self.assertIn("不足50元/吨", forecast["tips"])

    def test_calculate_forecast_downward(self):
        """测试原油大跌时的下调预测."""
        cycle_info = {
            "current_workday": 7,
            "prev_window": "2026-11-12",
            "current_date": "2026-11-23",
            "time_str": "2026年11月26日 24:00",
            "date_str": "2026年11月27日0点",
        }
        # 上轮均价约 90 美元，本轮跌至 80 美元 (下跌约 11%)
        brent_hist = {
            "2026-11-10": 95.0, "2026-11-11": 95.0, "2026-11-12": 95.0,
            "2026-11-16": 85.0, "2026-11-17": 85.0, "2026-11-23": 84.0,
        }
        wti_hist = {
            "2026-11-10": 88.0, "2026-11-11": 88.0, "2026-11-12": 88.0,
            "2026-11-16": 78.0, "2026-11-17": 78.0, "2026-11-23": 77.0,
        }
        last_adj = {
            "last_adjusted_date": "2026-11-13",
            "last_adjusted_gas92": -0.52,
        }
        forecast = calculate_forecast(cycle_info, brent_hist, wti_hist, last_adjusted_info=last_adj)
        self.assertEqual(forecast["trend"], "下调")
        self.assertLess(forecast["forecast_gas92"], 0)
        self.assertIn("目前第7/10个工作日", forecast["tips"])
        self.assertIn("综合原油变化率：", forecast["tips"])
        self.assertIn("预计下次调价", forecast["tips"])
        self.assertIn("92#变动：-", forecast["tips"])
        self.assertIn("上期（2026-11-13）92#变动：-0.52 元/升", forecast["tips"])

    def test_calculate_forecast_upward(self):
        """测试原油大涨时的上调预测."""
        cycle_info = {
            "current_workday": 6,
            "prev_window": "2026-11-12",
            "current_date": "2026-11-20",
            "time_str": "2026年11月26日 24:00",
            "date_str": "2026年11月27日0点",
        }
        # 上轮均价约 70 美元，本轮涨至 80 美元
        brent_hist = {
            "2026-11-10": 70.0, "2026-11-11": 70.0, "2026-11-12": 70.0,
            "2026-11-16": 80.0, "2026-11-17": 82.0, "2026-11-20": 83.0,
        }
        wti_hist = {
            "2026-11-10": 65.0, "2026-11-11": 65.0, "2026-11-12": 65.0,
            "2026-11-16": 75.0, "2026-11-17": 76.0, "2026-11-20": 77.0,
        }
        forecast = calculate_forecast(cycle_info, brent_hist, wti_hist)
        self.assertEqual(forecast["trend"], "上调")
        self.assertGreater(forecast["forecast_gas92"], 0)
        self.assertIn("目前第6/10个工作日", forecast["tips"])
        self.assertIn("92#变动：+", forecast["tips"])


if __name__ == "__main__":
    unittest.main()
