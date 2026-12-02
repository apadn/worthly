"""后端接口与计算逻辑测试。

每个测试使用独立的临时 SQLite 数据库（tmp_path），通过 DATA_DIR 环境变量注入。
"""
from datetime import date, timedelta

import os

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path):
    """每个测试一个独立数据库目录。"""
    os.environ["DATA_DIR"] = str(tmp_path)
    with TestClient(app) as c:
        yield c


def test_create_and_list_item(client):
    resp = client.post("/api/items", json={"name": "iPhone 15", "price": 5999, "purchase_date": "2026-01-01"})
    assert resp.status_code == 201
    body = resp.json()
    assert body["name"] == "iPhone 15"
    # days_used = (today - 2026-01-01).days，最少 1 天
    assert body["days_used"] >= 1
    assert abs(body["daily_cost"] - 5999 / body["days_used"]) < 0.01

    resp = client.get("/api/items")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 1
    assert items[0]["id"] == body["id"]


def test_purchase_today_days_used_is_one(client):
    today = date.today().isoformat()
    resp = client.post("/api/items", json={"name": "今日购入", "price": 100, "purchase_date": today})
    assert resp.status_code == 201
    body = resp.json()
    assert body["days_used"] == 1
    assert body["daily_cost"] == 100


def test_invalid_inputs_rejected(client):
    assert client.post("/api/items", json={"name": "", "price": 100, "purchase_date": "2026-01-01"}).status_code == 422
    assert client.post("/api/items", json={"name": "x", "price": 0, "purchase_date": "2026-01-01"}).status_code == 422
    assert client.post("/api/items", json={"name": "x", "price": -5, "purchase_date": "2026-01-01"}).status_code == 422
    future = (date.today() + timedelta(days=1)).isoformat()
    assert client.post("/api/items", json={"name": "x", "price": 10, "purchase_date": future}).status_code == 422


def test_blank_name_rejected(client):
    today = date.today().isoformat()
    assert client.post("/api/items", json={"name": "   ", "price": 100, "purchase_date": today}).status_code == 422


def test_non_finite_prices_rejected(client):
    today = date.today().isoformat()
    headers = {"Content-Type": "application/json"}
    raw_price = '{"name":"x","price":1e309,"purchase_date":"%s"}' % today
    raw_sale = (
        '{"name":"x","price":100,"purchase_date":"%s",'
        '"sold_date":"%s","sale_price":1e309}' % (today, today)
    )
    assert client.post("/api/items", content=raw_price, headers=headers).status_code == 422
    assert client.post("/api/items", content=raw_sale, headers=headers).status_code == 422


def test_update_and_delete(client):
    item = client.post("/api/items", json={"name": "键盘", "price": 300, "purchase_date": "2026-03-01"}).json()
    resp = client.put(
        f"/api/items/{item['id']}",
        json={"name": "键盘Pro", "price": 350, "purchase_date": "2026-03-01"},
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "键盘Pro"
    assert resp.json()["price"] == 350

    assert client.delete(f"/api/items/{item['id']}").status_code == 200
    assert client.delete(f"/api/items/{item['id']}").status_code == 404
    assert len(client.get("/api/items").json()) == 0


def test_stats_empty_and_with_data(client):
    stats = client.get("/api/stats").json()
    assert stats["total_items"] == 0
    assert stats["total_price"] == 0
    assert stats["avg_daily_cost"] == 0.0

    client.post("/api/items", json={"name": "耳机", "price": 499, "purchase_date": "2026-06-01"})
    stats = client.get("/api/stats").json()
    assert stats["total_items"] == 1
    assert abs(stats["total_price"] - 499) < 0.01


def test_stats_multiple_items_aggregation(client):
    client.post("/api/items", json={"name": "A", "price": 100, "purchase_date": "2026-01-01"})
    client.post("/api/items", json={"name": "B", "price": 300, "purchase_date": "2026-01-01"})
    stats = client.get("/api/stats").json()
    assert stats["total_items"] == 2
    assert abs(stats["total_price"] - 400) < 0.01
    assert stats["total_days"] == 2 * stats["avg_days_used"] or abs(stats["avg_days_used"] - stats["total_days"] / 2) < 0.01


# ---------------------------------------------------------------- 已卖出与盈亏

def test_sold_item_uses_sale_date_and_computes_profit(client):
    resp = client.post(
        "/api/items",
        json={
            "name": "iPhone 15 Pro",
            "price": 8999,
            "purchase_date": "2025-06-01",
            "sold_date": "2025-09-01",
            "sale_price": 7000,
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["is_sold"] is True
    # (2025-09-01 - 2025-06-01).days = 92
    assert body["days_used"] == 92
    assert abs(body["daily_cost"] - round(8999 / 92, 2)) < 0.01
    assert abs(body["profit"] - (-1999)) < 0.01
    assert abs(body["profit_rate"] - round(-1999 / 8999 * 100, 1)) < 0.01


def test_sold_on_purchase_day_counts_one_day(client):
    today = date.today().isoformat()
    resp = client.post(
        "/api/items",
        json={"name": "同日转手", "price": 100, "purchase_date": today, "sold_date": today, "sale_price": 120},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["days_used"] == 1
    assert body["profit"] == 20


def test_sale_prices_validation(client):
    base = {"name": "x", "price": 100, "purchase_date": "2025-06-01"}
    # 只给卖出价，没给卖出日期
    assert client.post("/api/items", json={**base, "sale_price": 80}).status_code == 422
    # 只给卖出日期，没给卖出价
    assert client.post("/api/items", json={**base, "sold_date": "2025-08-01"}).status_code == 422
    # 卖出日期早于购买日期
    assert client.post(
        "/api/items", json={**base, "sold_date": "2025-05-01", "sale_price": 80}
    ).status_code == 422
    # 卖出日期晚于今天
    future = (date.today() + timedelta(days=1)).isoformat()
    assert client.post(
        "/api/items", json={**base, "sold_date": future, "sale_price": 80}
    ).status_code == 422
    # 卖出价必须大于 0
    assert client.post(
        "/api/items", json={**base, "sold_date": "2025-08-01", "sale_price": 0}
    ).status_code == 422


def test_profit_stats_aggregate_sold_items(client):
    client.post(
        "/api/items",
        json={"name": "已卖A", "price": 100, "purchase_date": "2025-06-01", "sold_date": "2025-07-01", "sale_price": 80},
    )
    client.post("/api/items", json={"name": "在持B", "price": 300, "purchase_date": "2025-06-01"})
    stats = client.get("/api/stats").json()
    assert stats["total_items"] == 2
    assert stats["sold_count"] == 1
    assert stats["holding_count"] == 1
    assert abs(stats["total_sale_proceeds"] - 80) < 0.01
    assert abs(stats["total_profit"] - (-20)) < 0.01
    assert abs(stats["profit_rate"] - (-20.0)) < 0.01


def test_stats_empty_includes_profit_fields(client):
    stats = client.get("/api/stats").json()
    assert stats["sold_count"] == 0
    assert stats["holding_count"] == 0
    assert stats["total_sale_proceeds"] == 0
    assert stats["total_profit"] == 0


def test_init_db_migrates_old_table(tmp_path):
    """旧库（无卖出字段）启动时应自动补列，不丢数据。"""
    import sqlite3

    db = tmp_path / "digital_items.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE items (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,"
        " price REAL NOT NULL, purchase_date TEXT NOT NULL,"
        " created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO items (name, price, purchase_date, created_at, updated_at)"
        " VALUES ('旧物品', 500, '2025-01-01', '2025-01-01T00:00:00', '2025-01-01T00:00:00')"
    )
    conn.commit()
    conn.close()

    os.environ["DATA_DIR"] = str(tmp_path)
    from app.database import init_db

    init_db()

    conn = sqlite3.connect(db)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(items)")}
    rows = conn.execute("SELECT name FROM items").fetchall()
    conn.close()
    assert "sold_date" in cols
    assert "sale_price" in cols
    assert rows == [("旧物品",)]
