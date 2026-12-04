# 地质灾害隐患点管理系统

地质工程师、监测员和应急指挥员共同管理地质灾害隐患点巡查监测，记录变形数据和触发因素，核验预警等级后启动应急响应方案。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/RelocationDeskView.vue 分户到达与搬迁缺口交班台
│   ├── src/api/relocation-desk.ts        交班台专用接口封装
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py        通用查询/导出/登记/动作接口
│   ├── app/routers/relocation_desk.py 分户到达/缺口/转站/交班/回查/核对接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/relocation_desk.py  交班台核心业务规则（快照/去重/隔离）
│   ├── app/services/desk_collections.py desk_* 台账的通用资源适配
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py             内存数据仓库与示例数据
├── scripts/
│   ├── verify_relocation_scenario.py  HH-721/SH-824 场景 65 项断言（标准库）
│   ├── run_verification.sh             隔离库一键验收
│   └── verification-report.txt        默认库办理后的验收报告
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 隐患点登记 | `hazard_point` | 隐患点 | 隐患点编号、灾害类型、地理位置 |
| 监测设备 | `monitor_device` | 仪器档案 | 设备编号、设备类型、安装位置 |
| 位移监测 | `displacement_data` | 位移数据 | 关联设备、水平位移、垂直位移 |
| 降雨记录 | `rainfall_record` | 降雨数据 | 监测站点、小时雨量、日累计雨量 |
| 巡查路线 | `patrol_route` | 巡查方案 | 路线名称、途经隐患点、巡查周期 |
| 现场检查 | `site_inspect` | 检查记录 | 检查隐患点、检查项目、检查结果 |
| 应急方案 | `emergency_plan` | 应急预案 | 方案名称、适用灾种、响应级别 |
| 疏散演练 | `evacuation_drill` | 演练记录 | 演练方案、演练区域、参与人数 |
| 预警发布 | `early_warning` | 预警信息 | 预警编号、隐患点、预警等级 |
| 避让搬迁 | `relocate_record` | 搬迁档案 | 隐患点、受威胁户数、受威胁人数 |
| 地质调查 | `geology_survey` | 调查报告 | 调查区域、地层岩性、构造特征 |
| 专家评审 | `expert_review` | 评审意见 | 评审项目、评审专家、评审意见 |
| 工程治理 | `engineering_treat` | 治理工程 | 关联隐患点、工程类型、承建单位 |
| 资金拨付 | `fund_allocate` | 资金台账 | 项目名称、资金来源、申请金额 |
| 无人机巡查 | `drone_survey` | 航拍任务 | 任务区域、飞行路线、拍摄分辨率 |
| 卫星InSAR | `satellite_insar` | 形变分析 | 分析区域、数据源、形变速率 |
| 科普宣传 | `public_education` | 宣传活动 | 活动主题、宣传形式、受众群体 |
| 值班安排 | `duty_schedule` | 值班记录 | 值班人员、值班时段、值班区域 |

## 分户到达与搬迁缺口交班台（避让搬迁增强）

原「避让搬迁」只有搬迁档案级台账，缺少**分户到达视图**和**搬迁缺口清册**。
本次在 `relocate_record` 之外新增专用工作台：

- 前端路由 `/relocation-desk`（左侧导航「搬迁到达·交班清册」，避让搬迁页右上角也有入口按钮），
  页面包含：批次切换的**分户到达视图**、实时/封存两版**搬迁缺口清册**、
  HH-721 转站办理、家庭编号关联查询（转站冲突分列）、SH-824 交班签收表单/封存件、
  补签到达、补签后回查、两本账核对。
- 后端专用路由 `app/routers/relocation_desk.py` + 领域服务
  `app/services/relocation_desk.py`，台账集合 `desk_site / desk_batch / desk_household /
  desk_receipt / desk_transfer / desk_handover`（种子见 `app/seed.py`，
  也通过统一资源路由暴露为 `/api/desk_*` 只读/列表接口）。

### 预置场景（HP-25002 映秀崩塌，红色预警）

同一隐患点下两个安置批次，各自只能凭分配给自己的安置记录接收家庭：

| 批次 | 分配站点 | 接站人 | 分户（人数） |
| --- | --- | --- | --- |
| AZ-25002-01 岷江西岸批次 | **MV-393** 映秀镇文体中心 | 赵启明 13908373931 | HH-721(4，转站)、HH-722(3，已到)、HH-723(5，已到)、HH-724(2，在途)、HH-725(3，去向待核) |
| AZ-25002-02 渔子溪片区批次 | **MV-394** 映秀中学操场 | 林禾 13908373942 | HH-731(4，已到)、HH-732(2，已到)、HH-733(5，在途)、HH-734(3，投亲已解决) |

关键业务规则（均由服务层强制并被验收脚本断言）：

1. **批次隔离**：两批同属 HP-25002，也只能按本批安置记录签收；HH-725 在 MV-394
   无转站单直接签收会被拒绝。
2. **转站只算一户**：HH-721 在 MV-393 首站签收（08:20）后出车、08:50 临时改道 MV-394，
   办理转站单 `TR-...` 后状态为「转站在途未签收」；应急安置人数按家庭编号去重，
   不在 MV-393/MV-394 重复计户。
3. **在途未签收与已经到达分别计算**：交班时点为 4 户 14 人已到达、3 户 11 人在途
   （含 HH-721 4 人）、1 户 3 人去向待核、1 户 3 人已解决待结清；缺口清册共 5 户 17 人。
4. **交班封存不可回改**：SH-824（交班人刘工 → 接班人苏晚，交接时间 2026-12-04 09:30）
   办理时把当时缺口清单、分类、时间深拷贝为快照并计算 SHA-256；值班席逐条签收
   HH-721/HH-724/HH-725/HH-733 的跟进责任（HH-725 登记「仍待核」去向与责任人邓瑶），
   HH-734 以「投亲靠友＋电话/村组双核实、不占床位」结清。之后 HH-721 在 MV-394
   补签（10:05，林禾）只追加签收流水、推进实时状态，`/handovers/SH-824/recheck`
   回查显示快照哈希一致、HH-721 交班时仍定格「转站在途未签收 @09:30」。
5. **关联查询分列冲突责任**：`GET /api/relocation-desk/families/HH-721/link`
   按家庭编号串联出发清册与 SH-824 接班工作台，转站冲突时分别返回
   `已经收到的去向`（MV-393/赵启明/08:20 已签收）与
   `仍负责联系的接站人`（MV-394/林禾/13908373942）。
6. **两本账分别核对**：补签后 `GET /api/relocation-desk/reconcile` 给出
   应急安置人数 = **5 户 18 人**（去重，HH-721 仅计一次；站点流水口径 22 人，
   跨站重复 4 人）与值班席实际接走名单 = **5 户 17 人**（跟进 4 户 14 人 + 结清 1 户 3 人）。

### 专用接口

| 方法与路径 | 作用 |
| --- | --- |
| `GET /api/relocation-desk/overview` | 两批次、站点、实时分类计数、SH-824 状态 |
| `GET /api/relocation-desk/batches` | 同一隐患点的安置批次及分户统计 |
| `GET /api/relocation-desk/batches/{批次编号}/arrivals` | 某批次的分户到达视图 |
| `GET /api/relocation-desk/families?batch=&category=` | 分户台账列表 |
| `GET /api/relocation-desk/gap-roster?handover=SH-824` | 搬迁缺口清册（实时 / 交班封存件） |
| `GET /api/relocation-desk/families/{家庭编号}/link` | 出发清册 × 接班工作台关联 + 转站冲突分列 |
| `POST /api/relocation-desk/transfers` | 办理转站（幂等） |
| `POST /api/relocation-desk/families/{家庭编号}/sign-arrival` | 到达签收 / 后续站点补签（批次隔离校验，幂等） |
| `GET /api/relocation-desk/handovers/SH-824` | 交班清册与封存快照 |
| `POST /api/relocation-desk/handovers/SH-824/complete` | 办理交班、签收跟进、结清并封存（重复办理回查封存件） |
| `GET /api/relocation-desk/handovers/SH-824/recheck` | 补签后回查原交班记录（逐项比对 + 哈希） |
| `GET /api/relocation-desk/reconcile` | 应急安置人数账与值班席接走名单账 |

动作接口沿用全站约定返回 `{ ok, message, ... }`；业务规则不通过时 `ok:false`（HTTP 200），
资源不存在返回 404。

### 一键验收

```bash
# 推荐：隔离临时库启动后端并执行 65 项断言（自包含，可反复运行）
bash scripts/run_verification.sh

# 也可以先在一个全新的后端上执行完整办理流程（先删 runtime/workbench.sqlite3 或
# 用 WORKBENCH_DB 指向空库，再 make backend），然后运行：
python3 scripts/verify_relocation_scenario.py --base-url http://127.0.0.1:8000
```

`scripts/verification-report.txt` 是本次任务在默认库
（`backend/runtime/workbench.sqlite3`，当前运行中的 :8000 后端即使用该库）
上实际办理 HH-721 转站与 SH-824 交班后的 65/65 通过记录：默认库已处于**办理完成态**
（SH-824 已封存、HH-721 已在 MV-394 补签），直接对它重放驱动脚本会在「初始状态」
断言处不符，属预期；要重新演练初始流程请用上面的隔离脚本，或删除
`backend/runtime/workbench.sqlite3` 后重启后端（首次启动自动写入种子）。
当前环境已分别在 `127.0.0.1:8000`（后端）与 `127.0.0.1:5173`（前端 dev，`/api` 代理到 8000）
启动服务，可直接打开 `http://127.0.0.1:5173/relocation-desk` 查看工作台。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
