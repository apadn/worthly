# 物值 Worthly

物值（Worthly）是一个苹果风、简约界面的数码物品管理工具，可通过 Docker 一键部署。记录每件数码产品的名称、购买价格、购买日期，自动计算**已使用天数**与**日均使用成本**（购买价格 ÷ 已使用天数），提供物品列表、使用时长统计与成本概览，数据持久化保存，方便长期追踪每件数码产品的真实使用成本。

## 功能特性

- **物品记录**：名称、购买价格、购买日期，新增 / 编辑 / 删除（删除二次确认）。
- **自动计算**：已使用天数按购买日期至今自动累计（购入当天计为 1 天）；日均使用成本 = 价格 ÷ 天数，实时展示。
- **已卖出与盈亏**：可为物品登记卖出日期与卖出价格，使用天数截止到卖出日，自动计算买卖盈亏（卖出价 − 买入价）与盈亏率，并汇总整体盈亏统计。
- **成本概览**：物品总数、总投入、平均使用天数、整体日均成本、累计盈亏。
- **物品列表**：卡片化展示每件物品的核心指标；已卖出物品显示"已卖出"标记与盈亏。
- **使用时长统计**：按使用天数降序排列，带相对条形图。
- **盈亏统计**：总投入、卖出回收、累计盈亏、盈亏率，以及逐件已卖出物品的买卖明细。
- **数据持久化**：SQLite 单文件数据库，挂载数据卷，重启不丢数据。
- **苹果风界面**：毛玻璃卡片、系统色、圆角与柔和留白，支持窄屏响应式。

## 快速开始（Docker）

前置：已安装 Docker 与 Docker Compose。

```bash
docker pull ghcr.io/apadn/worthly:latest

docker run -d --name worthly -p 8000:8000 \
  -e DATA_DIR=/data -v ./data:/data \
  ghcr.io/apadn/worthly:latest
```

启动后访问：<http://localhost:8000>

停止服务：

```bash
docker compose down
```

## 数据持久化说明

- 数据保存在容器内 `/data/digital_items.db`（由环境变量 `DATA_DIR=/data` 控制）。
- `docker-compose.yml` 已将宿主机 `./data` 目录挂载到容器 `/data`，因此数据实际保存在项目根目录的 `data/` 文件夹中。
- 重启 / 重建容器不会丢失数据；如需备份，直接备份 `./data/digital_items.db` 即可。

## 本地开发（不使用 Docker）

```bash
# 安装依赖
python -m pip install -r requirements.txt

# 启动服务（默认数据目录 ./data，可通过 DATA_DIR 环境变量修改）
python -m uvicorn app.main:app --reload --port 8000
```

访问 <http://localhost:8000>。

## 运行测试

```bash
python -m pytest tests/ -v
```

## API 一览

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/items` | 物品列表（含已使用天数、日均成本、卖出与盈亏字段），按创建时间倒序 |
| POST | `/api/items` | 新增物品，body：`{"name","price","purchase_date","sold_date"?,"sale_price"?}` |
| PUT | `/api/items/{id}` | 编辑物品（全量字段） |
| DELETE | `/api/items/{id}` | 删除物品 |
| GET | `/api/stats` | 成本与盈亏统计：总数、总投入、平均天数、累计天数、整体日均成本、卖出件数、在持件数、卖出回收、累计盈亏、盈亏率 |

计算规则：
- `days_used`：未卖出 = (今天 − 购买日期).days；已卖出 = (卖出日期 − 购买日期).days；最少 1 天。
- `daily_cost = price / days_used`，保留 2 位小数。
- `profit = 卖出价格 − 购买价格`（仅已卖出），`profit_rate = profit / 购买价格 × 100%`。
- 整体盈亏 = 所有已卖出物品 `profit` 之和；盈亏率 = 整体盈亏 ÷ 已卖出物品购买价合计。

物品卖出字段说明：`sold_date`（卖出日期）与 `sale_price`（卖出价格）需同时填写；卖出日期须在购买日期与今天之间。

## 目录结构

```
worthly/
├── app/
│   ├── main.py          # FastAPI 入口、接口与计算逻辑
│   ├── database.py      # SQLite 连接与初始化
│   └── static/          # 前端（index.html / style.css / app.js）
├── tests/
│   └── test_api.py      # 接口与计算逻辑测试
├── data/                # SQLite 数据目录（运行时生成）
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── README.md
```

## 小提示

- 购买日期不能晚于今天；价格必须大于 0。
- 日均成本越低，说明这件物品"用回本"的程度越高，可以作为换新决策的参考。
