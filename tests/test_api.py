"""后端接口、账号注册、登录验证与计算逻辑测试。

每个测试使用独立的临时 SQLite 数据库（tmp_path），通过 DATA_DIR 环境变量注入。
已有账号的用例用 WORTHLY_USER / WORTHLY_PASSWORD 在启动时预置；
注册相关用例清掉这两个变量，走首次注册流程。
"""
import os
import sqlite3
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.main import app

USER = "tester"
PASSWORD = "test-pass-123"


@pytest.fixture(autouse=True)
def _reset_state():
    """清空登录失败计数，避免限流影响其他测试。"""
    auth._attempts.clear()
    auth.invalidate_cache()
    yield
    auth._attempts.clear()
    auth.invalidate_cache()


@pytest.fixture
def fresh(tmp_path):
    """未注册的空库：首次打开应被引导到注册页。"""
    os.environ["DATA_DIR"] = str(tmp_path)
    os.environ.pop("WORTHLY_USER", None)
    os.environ.pop("WORTHLY_PASSWORD", None)
    os.environ.pop("WORTHLY_RESET_PASSWORD", None)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def client(tmp_path):
    """已登录的客户端，每个测试一个独立数据库目录。"""
    os.environ["DATA_DIR"] = str(tmp_path)
    os.environ["WORTHLY_USER"] = USER
    os.environ["WORTHLY_PASSWORD"] = PASSWORD
    os.environ.pop("WORTHLY_RESET_PASSWORD", None)
    with TestClient(app) as c:
        resp = c.post("/api/auth/login", json={"username": USER, "password": PASSWORD})
        assert resp.status_code == 200
        yield c


@pytest.fixture
def anon(tmp_path):
    """未登录但已有账号的客户端。"""
    os.environ["DATA_DIR"] = str(tmp_path)
    os.environ["WORTHLY_USER"] = USER
    os.environ["WORTHLY_PASSWORD"] = PASSWORD
    os.environ.pop("WORTHLY_RESET_PASSWORD", None)
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------- 首次注册

def test_first_open_requires_register(fresh):
    assert fresh.get("/api/auth/status").json() == {
        "registered": False,
        "authenticated": False,
        "username": None,
    }
    for path in ("/", "/index.html", "/login.html"):
        resp = fresh.get(path, follow_redirects=False)
        assert resp.status_code in (302, 307), path
        assert resp.headers["location"] == "/setup.html", path
    assert fresh.get("/setup.html").status_code == 200
    assert fresh.get("/api/items").status_code == 403


def test_register_then_login_state(fresh):
    resp = fresh.post("/api/auth/register", json={"username": "apadn", "password": "strong-pass"})
    assert resp.status_code == 201
    assert resp.json()["username"] == "apadn"

    status = fresh.get("/api/auth/status").json()
    assert status == {"registered": True, "authenticated": True, "username": "apadn"}
    assert fresh.get("/api/items").status_code == 200
    assert fresh.get("/").status_code == 200
    assert fresh.get("/setup.html", follow_redirects=False).headers["location"] == "/login.html"

    fresh.post("/api/auth/logout")
    assert fresh.get("/api/items").status_code == 401
    assert fresh.get("/", follow_redirects=False).headers["location"] == "/login.html"
    assert fresh.post(
        "/api/auth/login", json={"username": "apadn", "password": "strong-pass"}
    ).status_code == 200


def test_register_only_once(fresh):
    assert fresh.post(
        "/api/auth/register", json={"username": "apadn", "password": "strong-pass"}
    ).status_code == 201
    resp = fresh.post("/api/auth/register", json={"username": "other", "password": "strong-pass"})
    assert resp.status_code == 403


@pytest.mark.parametrize(
    "payload",
    [
        {"username": "a", "password": "strong-pass"},
        {"username": "has space", "password": "strong-pass"},
        {"username": "x" * 33, "password": "strong-pass"},
        {"username": "apadn", "password": "short"},
        {"username": "apadn", "password": ""},
    ],
)
def test_register_rejects_invalid_input(fresh, payload):
    assert fresh.post("/api/auth/register", json=payload).status_code == 422


def test_username_is_case_insensitive(fresh):
    fresh.post("/api/auth/register", json={"username": "Apadn", "password": "strong-pass"})
    fresh.post("/api/auth/logout")
    assert fresh.post(
        "/api/auth/login", json={"username": "apadn", "password": "strong-pass"}
    ).status_code == 200


def test_password_not_stored_plain(tmp_path, fresh):
    fresh.post("/api/auth/register", json={"username": "apadn", "password": "strong-pass"})
    conn = sqlite3.connect(os.path.join(str(tmp_path), "digital_items.db"))
    try:
        stored = conn.execute("SELECT password_hash FROM users").fetchone()[0]
    finally:
        conn.close()
    assert "strong-pass" not in stored
    assert stored.startswith("pbkdf2_sha256$")


# ---------------------------------------------------------------- 登录验证

def test_api_requires_login(anon):
    assert anon.get("/api/items").status_code == 401
    assert anon.get("/api/stats").status_code == 401
    assert anon.post("/api/items", json={"name": "x", "price": 1, "purchase_date": "2026-01-01"}).status_code == 401
    assert anon.get("/api/auth/me").status_code == 401


def test_login_with_wrong_password_rejected(anon):
    resp = anon.post("/api/auth/login", json={"username": USER, "password": "wrong"})
    assert resp.status_code == 401
    assert anon.get("/api/items").status_code == 401


def test_login_logout_flow(anon):
    assert anon.post("/api/auth/login", json={"username": USER, "password": PASSWORD}).status_code == 200
    assert anon.get("/api/auth/me").json()["username"] == USER
    assert anon.get("/api/items").status_code == 200

    assert anon.post("/api/auth/logout").status_code == 200
    assert anon.get("/api/items").status_code == 401


def test_forged_cookie_rejected(anon):
    anon.cookies.set(auth.COOKIE_NAME, "eyJmYWtlIjoxfQ.bad-signature")
    assert anon.get("/api/items").status_code == 401


def test_index_redirects_to_login(anon):
    resp = anon.get("/", follow_redirects=False)
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "/login.html"
    assert anon.get("/login.html").status_code == 200


def test_index_served_when_logged_in(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "物值 Worthly" in resp.text


def test_login_rate_limited(anon):
    for _ in range(auth.MAX_FAILURES):
        assert anon.post("/api/auth/login", json={"username": USER, "password": "bad"}).status_code == 401
    resp = anon.post("/api/auth/login", json={"username": USER, "password": PASSWORD})
    assert resp.status_code == 429


def test_password_change_invalidates_session(client):
    token = client.cookies.get(auth.COOKIE_NAME)
    assert client.post(
        "/api/auth/password",
        json={"current_password": "wrong-pass", "new_password": "another-pass"},
    ).status_code == 400

    resp = client.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": "another-pass"},
    )
    assert resp.status_code == 200

    client.cookies.set(auth.COOKIE_NAME, token)
    assert client.get("/api/items").status_code == 401

    assert client.post(
        "/api/auth/login", json={"username": USER, "password": PASSWORD}
    ).status_code == 401
    assert client.post(
        "/api/auth/login", json={"username": USER, "password": "another-pass"}
    ).status_code == 200


def test_reset_env_clears_accounts(tmp_path):
    """WORTHLY_RESET_PASSWORD=1 启动后回到注册状态。"""
    os.environ["DATA_DIR"] = str(tmp_path)
    os.environ["WORTHLY_USER"] = USER
    os.environ["WORTHLY_PASSWORD"] = PASSWORD
    os.environ.pop("WORTHLY_RESET_PASSWORD", None)
    auth.invalidate_cache()
    with TestClient(app) as c:
        assert c.get("/api/auth/status").json()["registered"] is True

    os.environ["WORTHLY_RESET_PASSWORD"] = "1"
    os.environ.pop("WORTHLY_USER", None)
    os.environ.pop("WORTHLY_PASSWORD", None)
    auth.invalidate_cache()
    with TestClient(app) as c:
        assert c.get("/api/auth/status").json()["registered"] is False
    os.environ.pop("WORTHLY_RESET_PASSWORD", None)


# ---------------------------------------------------------------- 物品

def test_create_and_list_item(client):
    resp = client.post("/api/items", json={"name": "iPhone 15", "price": 5999, "purchase_date": "2026-01-01"})
    assert resp.status_code == 201
    body = resp.json()
    assert body["name"] == "iPhone 15"
    assert body["days_used"] >= 1
    assert abs(body["daily_cost"] - 5999 / body["days_used"]) < 0.01
    assert body["sale_count"] == 0
    assert body["is_sold"] is False

    items = client.get("/api/items").json()
    assert len(items) == 1
    assert items[0]["id"] == body["id"]


def test_purchase_today_days_used_is_one(client):
    today = date.today().isoformat()
    body = client.post("/api/items", json={"name": "今日购入", "price": 100, "purchase_date": today}).json()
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
    assert client.post("/api/items", content=raw_price, headers=headers).status_code == 422

    item = client.post("/api/items", json={"name": "x", "price": 100, "purchase_date": today}).json()
    raw_sale = '{"sold_date":"%s","price":1e309}' % today
    assert client.post(f"/api/items/{item['id']}/sales", content=raw_sale, headers=headers).status_code == 422


def test_update_and_delete(client):
    item = client.post("/api/items", json={"name": "键盘", "price": 300, "purchase_date": "2026-03-01"}).json()
    resp = client.put(f"/api/items/{item['id']}", json={"name": "键盘Pro", "price": 350, "purchase_date": "2026-03-01"})
    assert resp.status_code == 200
    assert resp.json()["name"] == "键盘Pro"
    assert resp.json()["price"] == 350

    assert client.delete(f"/api/items/{item['id']}").status_code == 200
    assert client.delete(f"/api/items/{item['id']}").status_code == 404
    assert client.get("/api/items").json() == []


def test_stats_empty_and_with_data(client):
    stats = client.get("/api/stats").json()
    assert stats["total_items"] == 0
    assert stats["total_price"] == 0
    assert stats["avg_daily_cost"] == 0.0

    client.post("/api/items", json={"name": "耳机", "price": 499, "purchase_date": "2026-06-01"})
    stats = client.get("/api/stats").json()
    assert stats["total_items"] == 1
    assert abs(stats["total_price"] - 499) < 0.01


# ---------------------------------------------------------------- 卖出记录

def _new_item(client, price=8999, purchase="2025-06-01"):
    return client.post(
        "/api/items", json={"name": "iPhone 15 Pro", "price": price, "purchase_date": purchase}
    ).json()


def test_add_sale_computes_profit_and_days(client):
    item = _new_item(client)
    resp = client.post(
        f"/api/items/{item['id']}/sales",
        json={"sold_date": "2025-09-01", "price": 7000, "platform": "闲鱼", "note": "配件齐全"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["sale_count"] == 1
    assert body["sale_total"] == 7000
    assert body["sales"][0]["platform"] == "闲鱼"
    assert body["is_partial_sold"] is True
    assert body["is_sold"] is False
    # 部分卖出仍在使用：天数截止到今天
    assert body["days_used"] == max((date.today() - date(2025, 6, 1)).days, 1)
    assert abs(body["profit"] - (-1999)) < 0.01
    assert abs(body["profit_rate"] - round(-1999 / 8999 * 100, 1)) < 0.01


def test_mark_sold_out_uses_last_sale_date(client):
    item = _new_item(client)
    client.post(f"/api/items/{item['id']}/sales", json={"sold_date": "2025-09-01", "price": 7000})
    resp = client.put(f"/api/items/{item['id']}/sold-out", json={"sold_out": True})
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_sold"] is True
    assert body["sold_out"] is True
    assert body["days_used"] == 92  # 2025-06-01 → 2025-09-01


def test_add_sale_with_sold_out_in_one_request(client):
    """登记卖出时可直接勾选全部卖出，无需先建记录再改状态。"""
    item = _new_item(client)
    resp = client.post(
        f"/api/items/{item['id']}/sales",
        json={"sold_date": "2025-09-01", "price": 7000, "platform": "闲鱼", "sold_out": True},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["sale_count"] == 1
    assert body["sold_out"] is True
    assert body["is_sold"] is True
    assert body["days_used"] == 92  # 2025-06-01 → 2025-09-01


def test_add_sale_sold_out_flag_can_clear(client):
    item = _new_item(client, price=1000)
    client.post(f"/api/items/{item['id']}/sales", json={"sold_date": "2025-07-01", "price": 300, "sold_out": True})
    body = client.post(
        f"/api/items/{item['id']}/sales", json={"sold_date": "2025-08-01", "price": 400, "sold_out": False}
    ).json()
    assert body["sale_count"] == 2
    assert body["sold_out"] is False
    assert body["is_partial_sold"] is True


def test_multiple_sales_sum_up(client):
    item = _new_item(client, price=1000)
    client.post(f"/api/items/{item['id']}/sales", json={"sold_date": "2025-07-01", "price": 300, "platform": "闲鱼"})
    client.post(f"/api/items/{item['id']}/sales", json={"sold_date": "2025-08-01", "price": 400, "platform": "转转"})
    body = client.put(f"/api/items/{item['id']}/sold-out", json={"sold_out": True}).json()
    assert body["sale_count"] == 2
    assert abs(body["sale_total"] - 700) < 0.01
    assert abs(body["profit"] - (-300)) < 0.01
    assert body["days_used"] == 61  # 2025-06-01 → 2025-08-01


def test_sale_validation(client):
    item = _new_item(client)
    base = f"/api/items/{item['id']}/sales"
    # 卖出日期早于购买日期
    assert client.post(base, json={"sold_date": "2025-05-01", "price": 100}).status_code == 422
    # 卖出日期晚于今天
    future = (date.today() + timedelta(days=1)).isoformat()
    assert client.post(base, json={"sold_date": future, "price": 100}).status_code == 422
    # 价格必须大于 0
    assert client.post(base, json={"sold_date": "2025-08-01", "price": 0}).status_code == 422
    # 平台名过长
    assert client.post(base, json={"sold_date": "2025-08-01", "price": 100, "platform": "x" * 31}).status_code == 422


def test_sold_out_requires_sale_record(client):
    item = _new_item(client)
    assert client.put(f"/api/items/{item['id']}/sold-out", json={"sold_out": True}).status_code == 422


def test_delete_sale_resets_sold_out(client):
    item = _new_item(client)
    sale = client.post(f"/api/items/{item['id']}/sales", json={"sold_date": "2025-09-01", "price": 7000}).json()["sales"][0]
    client.put(f"/api/items/{item['id']}/sold-out", json={"sold_out": True})

    resp = client.delete(f"/api/items/{item['id']}/sales/{sale['id']}")
    assert resp.status_code == 200
    assert resp.json()["sale_count"] == 0
    assert resp.json()["sold_out"] is False
    assert client.delete(f"/api/items/{item['id']}/sales/{sale['id']}").status_code == 404


def test_update_sale(client):
    item = _new_item(client)
    sale = client.post(f"/api/items/{item['id']}/sales", json={"sold_date": "2025-08-01", "price": 500}).json()["sales"][0]
    resp = client.put(
        f"/api/items/{item['id']}/sales/{sale['id']}",
        json={"sold_date": "2025-08-10", "price": 650, "platform": "朋友圈", "note": "同事收"},
    )
    assert resp.status_code == 200
    updated = resp.json()["sales"][0]
    assert updated["price"] == 650
    assert updated["platform"] == "朋友圈"
    assert updated["note"] == "同事收"


def test_update_item_cannot_move_purchase_after_sale(client):
    item = _new_item(client)
    client.post(f"/api/items/{item['id']}/sales", json={"sold_date": "2025-07-01", "price": 100})
    resp = client.put(
        f"/api/items/{item['id']}",
        json={"name": "x", "price": 8999, "purchase_date": "2025-08-01"},
    )
    assert resp.status_code == 422


def test_profit_stats_aggregate(client):
    sold = _new_item(client, price=100, purchase="2025-06-01")
    client.post(f"/api/items/{sold['id']}/sales", json={"sold_date": "2025-07-01", "price": 80})
    client.put(f"/api/items/{sold['id']}/sold-out", json={"sold_out": True})
    client.post("/api/items", json={"name": "在持B", "price": 300, "purchase_date": "2025-06-01"})

    stats = client.get("/api/stats").json()
    assert stats["total_items"] == 2
    assert stats["sold_count"] == 1
    assert stats["holding_count"] == 1
    assert stats["partial_count"] == 0
    assert abs(stats["total_sale_proceeds"] - 80) < 0.01
    assert abs(stats["total_profit"] - (-20)) < 0.01
    assert abs(stats["profit_rate"] - (-20.0)) < 0.01


def test_deleting_item_removes_sales(client):
    item = _new_item(client)
    client.post(f"/api/items/{item['id']}/sales", json={"sold_date": "2025-09-01", "price": 7000})
    assert client.delete(f"/api/items/{item['id']}").status_code == 200
    assert client.get("/api/stats").json()["total_sale_proceeds"] == 0


# ---------------------------------------------------------------- 数据库迁移

def test_init_db_migrates_legacy_sold_item(tmp_path):
    """旧库（items 里带 sold_date/sale_price）启动时迁移成卖出记录。"""
    db_path = tmp_path / "digital_items.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE items (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,"
        " price REAL NOT NULL, purchase_date TEXT NOT NULL, sold_date TEXT, sale_price REAL,"
        " created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO items (name, price, purchase_date, sold_date, sale_price, created_at, updated_at)"
        " VALUES ('旧物品', 500, '2025-01-01', '2025-03-01', 420, '2025-01-01T00:00:00', '2025-03-01T00:00:00')"
    )
    conn.execute(
        "INSERT INTO items (name, price, purchase_date, created_at, updated_at)"
        " VALUES ('在持物品', 800, '2025-02-01', '2025-02-01T00:00:00', '2025-02-01T00:00:00')"
    )
    conn.commit()
    conn.close()

    os.environ["DATA_DIR"] = str(tmp_path)
    from app.database import init_db

    init_db()
    init_db()  # 幂等：重复迁移不会产生重复记录

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT id, name, sold_out FROM items ORDER BY id").fetchall()
    sales = conn.execute("SELECT item_id, sold_date, price FROM sales").fetchall()
    conn.close()

    assert [r["name"] for r in rows] == ["旧物品", "在持物品"]
    assert rows[0]["sold_out"] == 1
    assert rows[1]["sold_out"] == 0
    assert len(sales) == 1
    assert sales[0]["sold_date"] == "2025-03-01"
    assert sales[0]["price"] == 420


# ---------------------------------------------------------------- 版本号

def test_version_endpoint_and_pages(anon):
    """版本接口、页面上的版本号、静态资源缓存参数三者一致。"""
    import re
    from pathlib import Path

    from app import __version__

    assert anon.get("/api/version").json() == {"version": __version__}

    static = Path(__file__).resolve().parent.parent / "app" / "static"
    for name in ("index.html", "login.html", "setup.html"):
        html = (static / name).read_text(encoding="utf-8")
        assert "v" + __version__ in html, f"{name} 未显示版本号"
        for ver in re.findall(r"\?v=([0-9.]+)", html):
            assert ver == __version__, f"{name} 缓存参数版本不一致：{ver}"


def test_version_available_before_setup(tmp_path, monkeypatch):
    """注册前也能读到版本号，方便核对镜像是否更新。"""
    from fastapi.testclient import TestClient

    from app import __version__
    from app.main import app

    monkeypatch.delenv("WORTHLY_USER", raising=False)
    monkeypatch.delenv("WORTHLY_PASSWORD", raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))

    with TestClient(app) as c:
        assert c.get("/api/version").status_code == 200
        assert c.get("/api/version").json()["version"] == __version__
        assert c.get("/api/items").status_code == 403
