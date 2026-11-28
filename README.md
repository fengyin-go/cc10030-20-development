# 航次编排协作台

航运调度员、船长和港口代理共同编排航线、分配船舶、登记货物并跟踪每个航次的装载与到港状态。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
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
| 船舶档案 | `vessel` | 船舶 | 船名、总吨位、载重吨 |
| 航线编排 | `route` | 航线 | 起运港、目的港、经停港口 |
| 航次编排 | `voyage` | 航次 | 船舶编号、航线编号、计划离港 |
| 货物登记 | `cargo` | 货物 | 货物品名、托运方、件数 |
| 船员排班 | `crew_shift` | 排班单 | 船员姓名、岗位、上船日期 |
| 燃料记录 | `fuel_log` | 燃料记录 | 船舶编号、加油港口、燃料类型 |
| 港口挂靠 | `port_call` | 挂靠记录 | 航次编号、挂靠港口、预计到港 |
| 箱号登记 | `container` | 集装箱 | 箱号、箱型尺寸、封条编号 |
| 气象预警 | `weather_alert` | 预警通知 | 预警海域、预警类型、预警等级 |
| 事故记录 | `accident_log` | 事故记录 | 发生时间、发生海域、涉事船舶 |
| 船舶检验 | `inspection` | 检验记录 | 船舶编号、检验类型、检验机构 |
| 检验证据批次 | `inspection_package` | 复检包（含分项收件事实） | 批次编号、船舶编号、批次状态、经办人员 |
| 通关申报 | `clearance` | 申报单 | 航次编号、申报类型、申报港口 |
| 租船合约 | `charter` | 合约单 | 租用船舶、承租方、日租金 |
| 泊位安排 | `berth` | 泊位安排 | 港口名称、泊位编号、靠泊船舶 |
| 舱单编制 | `manifest` | 舱单 | 航次编号、货物清单、托运方汇总 |
| 航海日志 | `voyage_log` | 日志条目 | 航次编号、记录时刻、船位经纬度 |
| 船舶保养 | `maintenance` | 保养记录 | 船舶编号、保养项目、保养周期 |
| 船员证书 | `crew_cert` | 证书记录 | 船员姓名、证书类型、证书编号 |
| 调度指令 | `dispatch_note` | 指令单 | 接收船舶、指令内容、发出时间 |
| 费率核算 | `tariff` | 费率单 | 服务项目、计费单位、标准费率 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载真实业务差异并维持36题位容量。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 检验证据批次（复检包）业务链

船舶检验支持按证据批量受理，多选结果保存为一只复检包，并驱动船舶保养核验：

1. **批量确认**：在「船舶检验」勾选同一船舶的多条复检记录，调用
   `POST /api/inspection/batch-confirm`，多选结果逐条落为「已确认」并生成一个
   检验证据批次（复检包），同一检验不能重复入包、跨船不能同包。
2. **包内逐条收件**：`POST /api/inspection_package/{id}/items/{item_id}/actions`
   - `接收原件`：先到的检验原件逐条核对收件（如电力原件）；
   - `标记等新件`：迟到的旧证明只保留收件事实、不取得核验资格（如冷却旧证）；
   - `签收新件`：新证明补报后回到同一只复检包签收，原等新件记录保留不丢。
   - 分项状态为「待收件 / 已收件 / 待新件 / 新件已收件」，包状态由分项事实派生；
     全部分项取得收件事实前不能 `POST /api/inspection_package/{id}/sign` 出具正式签名，
     签名后包内收件事实冻结。
3. **保养核验联动**：保养单先「申请验收」关联复检包分项，再「核验保养」。
   - 必须同船、分项已取得收件事实（已收件/新件已收件）；「待新件」分项（尚未看过的
     新冷却证明）不具备核验资格，保养单保留待办；
   - 电力分项凭据齐备即可单独核验通过，不因同包冷却新件待核查而挂起，保养单注明
     凭据与保留待办原因；
   - 同一复检包同一分项的签名只赋予一次保养核验资格，取用后记录 `consumed_by`，
     第二笔保养再核验会被拒绝；
   - 以旧证办理、没有批次关联的历史保养仍可通过「核对原件」追溯原件。

领域：应用开发
子方向：web前端/全栈开发
