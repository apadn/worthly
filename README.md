# 物值 Worthly

物值（Worthly）是一个苹果风、简约界面的数码物品管理工具，可通过 Docker 一键部署。记录每件数码产品的名称、购买价格、购买日期，自动计算**已使用天数**与**日均使用成本**（购买价格 ÷ 已使用天数），支持二手卖出记录与盈亏核算，数据持久化保存，方便长期追踪每件数码产品的真实使用成本。

## 功能特性

- **账号登录**：首次打开强制注册账号，密码只存 PBKDF2 摘要，未登录不返回任何数据。
- **物品记录**：名称、购买价格、购买日期，新增 / 编辑 / 删除（删除二次确认）。
- **自动计算**：已使用天数按购买日期至今自动累计（购入当天计为 1 天）；日均使用成本 = 价格 ÷ 天数，实时展示。
- **二手卖出**：一件物品可登记多笔卖出记录（分次卖出、配件单卖），每笔记录卖出日期、价格、平台/买家与备注；登记时可勾选「这笔卖完就下架」，与记录一并标记为已全部卖出，使用天数截止到最后一笔卖出日期。
- **盈亏核算**：卖出合计 − 买入价，逐件显示盈亏与盈亏率，部分卖出时按全额成本计为账面盈亏。
- **成本概览**：物品总数、总投入、平均使用天数、整体日均成本、累计盈亏。
- **物品列表**：卡片化展示每件物品的核心指标；已卖出 / 部分卖出分别标记。
- **使用时长统计**：按使用天数降序排列，带相对条形图。
- **盈亏统计**：总投入、卖出回收、累计盈亏、盈亏率，以及逐件卖出明细。
- **数据持久化**：SQLite 单文件数据库，挂载数据卷，重启不丢数据。
- **苹果风界面**：毛玻璃卡片、系统色、圆角与柔和留白，支持窄屏响应式。

## 快速开始（Docker）

前置：已安装 Docker 与 Docker Compose。

```bash
docker run -d --name worthly -p 8000:8000 \
  -e DATA_DIR=/data \
  -v ./data:/data \
  ghcr.io/apadn/worthly:latest
```

或从源码构建：

```bash
docker compose up -d --build
```

启动后访问 <http://localhost:8000>，首次打开会进入注册页，设置账号密码后自动登录。

停止服务：

```bash
docker compose down
```

## 账号与登录

账号存在数据库里，第一次打开页面注册，密码只保存 PBKDF2-HMAC-SHA256 加盐摘要。

| 环境变量 | 说明 | 默认 |
|----------|------|------|
| `WORTHLY_SESSION_DAYS` | 登录有效期（天） | `30` |
| `WORTHLY_USER` / `WORTHLY_PASSWORD` | 可选，库里还没有账号时按此预置账号，跳过注册页 | 无 |
| `WORTHLY_RESET_PASSWORD` | 设为 `1` 启动时清空账号，重新走注册（忘记密码用） | 无 |

- 点击右上角用户名可修改密码，改完其他设备的登录状态自动失效。
- 登录状态用 HMAC 签名的 HttpOnly cookie 保存，签名密钥存在数据目录 `.session_secret`。
- 连续 5 次密码错误锁定该 IP 60 秒。

## 数据持久化说明

- 数据保存在容器内 `/data/digital_items.db`（由环境变量 `DATA_DIR=/data` 控制）。
- `docker-compose.yml` 已将宿主机 `./data` 目录挂载到容器 `/data`，因此数据实际保存在项目根目录的 `data/` 文件夹中。
- 会话签名密钥保存在同目录的 `.session_secret`，删除后所有登录状态失效。
- 重启 / 重建容器不会丢失数据；如需备份，直接备份 `./data/digital_items.db` 即可。

## 本地开发（不使用 Docker）

```bash
# 安装依赖
python -m pip install -r requirements.txt

# 启动服务（默认数据目录 ./data，可通过 DATA_DIR 环境变量修改）
python -m uvicorn app.main:app --reload --port 8000
```

访问 <http://localhost:8000>，首次打开会进入注册页。

## 运行测试

```bash
python -m pytest tests/ -v
```

## API 一览

除 `/api/auth/*` 外，所有接口都需要登录（cookie），未登录返回 401。

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/auth/status` | 是否已注册、当前是否已登录（公开） |
| POST | `/api/auth/register` | 注册第一个账号，body：`{"username","password"}`；已有账号返回 403 |
| POST | `/api/auth/login` | 登录，body：`{"username","password"}`，成功后写入会话 cookie |
| POST | `/api/auth/logout` | 退出登录 |
| GET | `/api/auth/me` | 当前登录账号 |
| GET | `/api/version` | 当前运行版本，用于核对镜像是否更新 |
| POST | `/api/auth/password` | 修改密码，body：`{"current_password","new_password"}` |
| GET | `/api/items` | 物品列表（含卖出记录、已使用天数、日均成本、盈亏），按创建时间倒序 |
| POST | `/api/items` | 新增物品，body：`{"name","price","purchase_date"}` |
| PUT | `/api/items/{id}` | 编辑物品（名称、价格、购买日期） |
| DELETE | `/api/items/{id}` | 删除物品及其卖出记录 |
| POST | `/api/items/{id}/sales` | 新增卖出记录，body：`{"sold_date","price","platform"?,"note"?,"sold_out"?}`；`sold_out` 为 true 时同时标记全部卖出 |
| PUT | `/api/items/{id}/sales/{sale_id}` | 修改卖出记录 |
| DELETE | `/api/items/{id}/sales/{sale_id}` | 删除卖出记录 |
| PUT | `/api/items/{id}/sold-out` | 标记是否已全部卖出，body：`{"sold_out":true}` |
| GET | `/api/stats` | 统计：总数、总投入、平均天数、累计天数、日均成本、卖出/部分卖出/在持件数、卖出回收、累计盈亏、盈亏率 |

计算规则：
- `days_used`：未全部卖出 = (今天 − 购买日期).days；已全部卖出 = (最后一笔卖出日期 − 购买日期).days；最少 1 天。
- `daily_cost = price / days_used`，保留 2 位小数。
- `sale_total` = 该物品所有卖出记录金额之和；`profit = sale_total − price`，部分卖出时同样计算，表示按全额成本计的账面盈亏。
- `profit_rate = profit / price × 100%`。
- 整体盈亏 = 有卖出记录的物品 `profit` 之和；盈亏率 = 整体盈亏 ÷ 这些物品的购买价合计。
- 卖出日期须在购买日期与今天之间；平台最多 30 字，备注最多 200 字。

## 目录结构

```
worthly/
├── app/
│   ├── main.py          # FastAPI 入口、接口与计算逻辑
│   ├── auth.py          # 账号、会话签名与登录限流
│   ├── database.py      # SQLite 连接、建表与旧库迁移
│   └── static/          # 前端页面、样式、脚本与图标（favicon / manifest）
├── tests/
│   └── test_api.py      # 接口、登录与计算逻辑测试
├── data/                # SQLite 数据目录（运行时生成）
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── LICENSE
└── README.md
```

## 小提示

- 购买日期不能晚于今天；价格必须大于 0。
- 日均成本越低，说明这件物品"用回本"的程度越高，可以作为换新决策的参考。

## 许可证

[MIT](LICENSE)
