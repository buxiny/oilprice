# 更新日志

## v1.2.1

### 优化（Optimize）
- **优化调价提示（`tips`）多行排版格式**：
  - 第一行：展示当前工作日进度与综合原油变化率（例如：`目前第7/10个工作日，综合原油变化率：-6.53%`）。
  - 第二行：展示预计下次调价具体时点及 92# 预计变动（例如：`预计下次调价 2026-11-26 24点 92#变动：-0.40 元/升`，搁浅时清晰提示不足 50 元/吨）。
  - 第三行：展示上一期官方实际调价对比（例如：`上期（2026-11-13）92#变动：-0.52 元/升`）。
- **Lovelace 卡片模板渲染增强**：
  - 亮色版与深色版看板模板全面优化为 `white-space: pre-line;` 优雅多行展示，字体间距舒适，一目了然。

---

## v1.2.0

### 重大特性（Feat）
- **发改委科学预测引擎（方案一）**：
  - 新增 `custom_components/oilprice/engine.py` 测算引擎，内置发改委 10 个工作日计价调价日历机制。
  - 自动对接新浪财经国际原油（布伦特 Brent + WTI）每日滚动加权收盘价，实时计算原油综合变化率 $\Delta\%$。
  - 每日科学测算预期调价幅度（元/吨及折合各油品每升金额），彻底解决第三方网站停留在上轮历史公告（如死显 11/12 旧信息）的痛点。
  - 严格支持发改委 50 元/吨红线搁浅机制智能识别，不足 50 元/吨时自动提示“预计不作调整(不足50元/吨)”。
- **东方财富权威金融数据中心同步**：
  - 首选对接东方财富官方国内成品油数据库 API，实现全国 31 个省市 92#、95#、98# 汽油及 0# 柴油基准价秒级精准同步。
  - 保留多级网络降级兜底保障机制，确保极端网络环境下的高可用性。
- **扩展属性（Attributes）增强**：
  - 为调价提示及传感器实体增加工作日进度（`workday`）、变化率百分比（`rate_percent`）、预计吨调价（`forecast_delta_ton`）、92/95/0号每升预测变动、国际油价行情（`brent_price` / `wti_price`）以及上期实际调价值等丰富指标。
- **CI/CD 自动化发布工作流**：
  - 新增 `.github/workflows/release.yml`，严格支持带有中文说明的自动化 GitHub Release 发布与 HACS 资产打包。

---

## v1.0.1

### 新增
- 全面切换为 UI 配置流程（无需 `configuration.yaml`）。
- 新增“更新周期（小时）”配置：必填数字输入，默认 `12`，范围 `1-168`。
- 新增设备控制按钮：`button.you_jie_<region_slug>_refresh`，点击后立即刷新。
- 新增亮色/深色 Lovelace 模板：`油价卡片模板.yaml`、`油价卡片模板-深色.yaml`。

### 变更
- 传感器模型从“单实体+属性”升级为“多实体状态输出”。
- 油价字段改为独立状态实体（示例：北京）：
  - `sensor.you_jie_bei_jing_gas92`
  - `sensor.you_jie_bei_jing_gas95`
  - `sensor.you_jie_bei_jing_gas98`
  - `sensor.you_jie_bei_jing_die0`
  - `sensor.you_jie_bei_jing_time`
  - `sensor.you_jie_bei_jing_tips`
  - `sensor.you_jie_bei_jing_update_time`
  - `sensor.you_jie_bei_jing_friendly_name`

### 迁移
- 自动清理旧单实体模型，避免和新多实体并存。
- 自动规范按钮实体命名。

### 可能影响（Breaking Changes）
- 旧卡片若读取 `state_attr(sensor.xxx, 'gas92')`，需改为读取独立实体状态（如 `states('sensor.you_jie_bei_jing_gas92')`）。
- 升级后建议重启 Home Assistant 或重载一次本集成以完成迁移。
