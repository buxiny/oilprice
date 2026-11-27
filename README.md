# 油价 HomeAssistant 官方调价预测集成 (Oil Price)

本集成专为 **Home Assistant** 设计，提供中国大陆各省市（31个省/直辖市）的**最新成品油零售限价（92#、95#、98#汽油及0#柴油）**，并内置**国家发改委成品油调价测算引擎**，实时跟踪国际原油走势预测下一次调价的调整幅度与趋势。

---

## 🌟 核心特性

- **发改委科学预测引擎（告别旧信息）**：
  - 传统油价插件多依赖第三方抓取，常年停留在上轮调价的旧文案。
  - 本集成内置国家发改委 10 个工作日调价日历机制，自动获取国际原油（布伦特 Brent + WTI）每日滚动加权收盘价，实时计算原油变化率 $\Delta\%$。
  - 每日精准展示：**当前工作日进度（如 7/10）**、**预计涨跌幅度（元/升 与 元/吨）**、**下次调价倒计时**。
  - 严格支持发改委 **50 元/吨调价红线（搁浅机制）** 智能识别。
- **权威官方油价同步**：
  - 首选对接**东方财富数据中心**官方成品油数据库，全国各省市价格 100% 准确同步，免除小网站爬虫反爬与格式变更风险。
  - 支持多级网络降级兜底保障。
- **全标号覆盖**：92# 汽油、95# 汽油、98# 汽油、0# 柴油。
- **一键即时更新**：支持创建一键刷新按钮实体，点击即刻同步最新原油与油价数据。
- **向下完美兼容**：无缝支持各类 Lovelace 油价卡片模板与自动化提醒。

---

## 📦 安装与配置

### 方法 1: 通过 Home Assistant 官方 Marketplace 安装 (推荐)
> 适用于最新版 Home Assistant（设置 -> Marketplace / 应用市场）

1. 打开 Home Assistant，进入 **设置 (Settings)** -> **Marketplace (应用市场)**。
2. 在 Marketplace 中浏览或搜索社区内容（也可在右上角管理菜单中添加自定义仓库地址：`https://github.com/buxiny/oilprice`）。
3. 找到 **油价 (Oil Price)** 集成，点击 **下载 / 安装 (Install)**。
4. 安装完成后，根据提示**重启 Home Assistant**。

*(注：如果使用较早版本的 Home Assistant / HACS 环境，亦可在 HACS 中添加自定义存储库 `https://github.com/buxiny/oilprice` 进行安装)*

### 方法 2: 手动复制安装 (离线/网络受限推荐)

1. 前往本仓库 [Releases 页面](https://github.com/buxiny/oilprice/releases) 下载最新版本的 `oilprice.zip`，或直接下载本仓库源码包。
2. 解压后将 `custom_components/oilprice` 文件夹完整复制到 Home Assistant 配置目录中的 `custom_components` 下（即 `/config/custom_components/oilprice`）。
3. 重启 Home Assistant。

---

## ⚙️ 添加与配置集成

1. 重启后进入 **设置 -> 设备与服务 -> 添加集成**。
2. 搜索并选择 **油价 (Oil Price)**。
3. 在弹出窗口中选择您所在的**省份/地区**（如广东、北京、浙江等）。
4. 设置更新周期（小时，默认 12 小时）。
5. 提交后系统将自动生成对应省份的设备和传感器实体。

---

## 📊 实体与属性说明

以广东（`guangdong`）为例，集成将自动生成以下实体：

| 实体 ID | 实体名称 | 说明 | 示例状态 / 格式 |
| :--- | :--- | :--- | :--- |
| `sensor.you_jie_guang_dong_gas92` | 油价-广东-92#汽油 | 92号汽油实时最高零售价 | `8.39` (元/升) |
| `sensor.you_jie_guang_dong_gas95` | 油价-广东-95#汽油 | 95号汽油实时最高零售价 | `9.09` (元/升) |
| `sensor.you_jie_guang_dong_gas98` | 油价-广东-98#汽油 | 98号汽油实时最高零售价 | `11.09` (元/升) |
| `sensor.you_jie_guang_dong_die0` | 油价-广东-0#柴油 | 0号柴油实时最高零售价 | `8.06` (元/升) |
| `sensor.you_jie_guang_dong_time` | 油价-广东-下次调价 | 下次发改委调价窗口窗口时间 | `2026年11月26日 24:00` |
| `sensor.you_jie_guang_dong_next_adjust_date` | 油价-广东-调价日期 | 下次调价实际生效日期 | `2026年11月27日0点` |
| `sensor.you_jie_guang_dong_workday` | 油价-广东-调价进度 | 发改委计价周期工作日进度 | `第7/10个工作日（变化率 -6.50%）` |
| `sensor.you_jie_guang_dong_forecast_gas92` | 油价-广东-预计变动 | 92号汽油本轮预计调价值 | `-0.40 元/升` |
| `sensor.you_jie_guang_dong_last_adjusted_gas92` | 油价-广东-上期变动 | 92号汽油上期实际调价值及日期 | `-0.35 元/升（2026-11-27）` |
| `sensor.you_jie_guang_dong_adjust_news` | 油价-广东-调价新闻 | 新闻媒体最新调价快讯（最后两天自动标注临近调价） | `【临近调价】11月27日：汽油下跌440元/吨...` |
| `sensor.you_jie_guang_dong_tips` | 油价-广东-调价提示 | 发改委预测与变动详情（Markdown分行） | `目前第7/10个工作日，综合原油变化率：-6.50%`... |
| `sensor.you_jie_guang_dong_trend` | 油价-广东-趋势 | 预计调价方向 | `下调` / `上调` / `搁浅` |
| `sensor.you_jie_guang_dong_update_time` | 油价-广东-更新时间 | 数据最新同步时间戳 | `2026-11-23 11:50:00` |
| `button.you_jie_guang_dong_refresh` | 油价-广东-立即更新 | 手动即时触发刷新按钮 | 按钮动作实体 |

### 🔍 调价提示 (`tips`) 包含的高价值属性（Attributes）
在卡片或自动化中，您可以通过 `state_attr('sensor.you_jie_guang_dong_tips', 'xxx')` 读取以下指标：
- `workday`: 工作日进度（如 `7/10`）
- `rate_percent`: 综合原油变化率（如 `-6.53`%）
- `forecast_delta_ton`: 预计吨价变动（如 `-555.4` 元/吨）
- `forecast_gas92`: 92号汽油预计每升变动（如 `-0.40` 元/升）
- `forecast_die0`: 0号柴油预计每升变动（如 `-0.47` 元/升）
- `brent_price`: 挂靠国际布伦特原油价格（如 `92.34` 美元/桶）
- `wti_price`: 挂靠国际 WTI 原油价格（如 `83.23` 美元/桶）
- `last_adjusted_gas92`: 上一轮实际调整幅度（如 `-0.52` 元/升）
- `last_adjusted_date`: 上一轮实际调价日期（如 `2026-11-13`）

---

## 🎨 仪表盘卡片配置

在概览页面添加「手动」卡片，复制仓库内提供的模板：
- 亮色版：[油价卡片模板.yaml](file:///mnt/agy-pj/oilprice/油价卡片模板.yaml)
- 深色版：[油价卡片模板-深色.yaml](file:///mnt/agy-pj/oilprice/油价卡片模板-深色.yaml)

将模板中的实体地区后缀替换为您所配置的拼音缩写（如 `bei_jing` 替换为 `guang_dong`）即可。

---

## 📄 许可证

本项目基于 [MIT License](file:///mnt/agy-pj/oilprice/LICENSE) 开放源代码。
