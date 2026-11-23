"""Live end-to-end test against real data endpoints."""

import sys
import unittest
from datetime import datetime, timezone
import aiohttp

from tests.test_api import _install_stub_modules, _load_api_module

_install_stub_modules()
api = _load_api_module()


class LiveApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_live_fetch_guangdong(self):
        """测试在线真实拉取广东油价与发改委预测."""
        async with aiohttp.ClientSession() as session:
            with unittest.mock.patch("custom_components.oilprice.api.async_get_clientsession", return_value=session):
                data = await api.async_fetch_oilprice(hass=object(), region="guangdong")

            print("\n" + "=" * 50)
            print(f"【真实测试输出】地区: {data.get('region_name')} ({data.get('region')})")
            print(f"当前油价: 92#={data.get('gas92')}元/升, 95#={data.get('gas95')}元/升, 98#={data.get('gas98')}元/升, 0#柴油={data.get('die0')}元/升")
            print(f"下次调价窗口: {data.get('time')}")
            print(f"调价生效日期: {data.get('next_adjust_date')}")
            print(f"发改委预测提示: {data.get('tips')}")
            print(f"预计调价趋势: {data.get('trend')}")
            print(f"计价周期工作日进度: {data.get('workday')}")
            print(f"国际原油变化率: {data.get('rate_percent')}%")
            print(f"92号预计变动幅度: {data.get('forecast_gas92')} 元/升")
            print(f"0号柴油预计变动幅度: {data.get('forecast_die0')} 元/升")
            print(f"国际原油参考价格: 布伦特=${data.get('brent_price')}, WTI=${data.get('wti_price')}")
            print(f"上期实际调价: 92#变动 {data.get('last_adjusted_gas92')}元/升, 调价日 {data.get('last_adjusted_date')}")
            print("=" * 50 + "\n")

            self.assertIsNotNone(data.get("gas92"))
            self.assertIsNotNone(data.get("gas95"))
            self.assertIsNotNone(data.get("time"))
            self.assertIn("工作日", data.get("tips"))
            self.assertIn(data.get("trend"), ("上调", "下调", "搁浅"))


if __name__ == "__main__":
    unittest.main()
