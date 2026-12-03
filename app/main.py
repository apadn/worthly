"""物值 Worthly - FastAPI 后端入口与接口。"""
import math
import os
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import __version__, auth
from .database import get_db, init_db

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
PLATFORM_LIMIT = 30
NOTE_LIMIT = 200


# ---------------------------------------------------------------- 数据模型

class LoginIn(BaseModel):
    username: str = Field(default="", max_length=64)
    password: str = Field(default="", max_length=128)


class RegisterIn(BaseModel):
    """首次注册：用户名与密码，密码规则见 auth 模块。"""
    model_config = ConfigDict(extra="forbid")

    username: str = Field(default="", max_length=32)
    password: str = Field(default="", max_length=128)


class PasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(default="", max_length=128)
    new_password: str = Field(default="", max_length=128)


class ItemIn(BaseModel):
    """新增/编辑物品：只含购买信息，卖出记录单独维护。"""
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, description="物品名称")
    price: float = Field(gt=0, allow_inf_nan=False, description="购买价格")
    purchase_date: date = Field(description="购买日期")

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("物品名称不能为空")
        return v

    @field_validator("purchase_date")
    @classmethod
    def purchase_date_not_future(cls, v: date) -> date:
        if v > date.today():
            raise ValueError("购买日期不能晚于今天")
        return v


class SaleIn(BaseModel):
    """卖出记录：日期、价格必填，平台与备注选填。"""
    model_config = ConfigDict(extra="forbid")

    sold_date: date = Field(description="卖出日期")
    price: float = Field(gt=0, allow_inf_nan=False, description="卖出价格")
    platform: Optional[str] = Field(default="", max_length=PLATFORM_LIMIT, description="平台或买家")
    note: Optional[str] = Field(default="", max_length=NOTE_LIMIT, description="备注")
    sold_out: Optional[bool] = Field(
        default=None, description="登记这笔后是否标记为全部卖出；不传表示不改动"
    )

    @field_validator("platform", "note", mode="before")
    @classmethod
    def trim_text(cls, v):
        if v is None:
            return ""
        return str(v).strip()


class SoldOutIn(BaseModel):
    sold_out: bool = True


# ---------------------------------------------------------------- 计算逻辑

def _today() -> date:
    return date.today()


def _group_sales(conn, item_ids: Optional[List[int]] = None) -> Dict[int, List[dict]]:
    """按物品分组取出卖出记录，避免逐条查询。"""
    if item_ids is None:
        rows = conn.execute("SELECT * FROM sales ORDER BY sold_date ASC, id ASC").fetchall()
    else:
        if not item_ids:
            return {}
        marks = ",".join("?" * len(item_ids))
        rows = conn.execute(
            f"SELECT * FROM sales WHERE item_id IN ({marks}) ORDER BY sold_date ASC, id ASC",
            tuple(item_ids),
        ).fetchall()

    grouped: Dict[int, List[dict]] = {}
    for row in rows:
        grouped.setdefault(row["item_id"], []).append(
            {
                "id": row["id"],
                "sold_date": row["sold_date"],
                "price": row["price"],
                "platform": row["platform"] or "",
                "note": row["note"] or "",
            }
        )
    return grouped


def item_to_dict(row, sales: List[dict], today: date) -> dict:
    """汇总一件物品的使用成本与卖出盈亏。

    - 已全部卖出：使用天数截止到最后一笔卖出日期；否则截止到今天。
    - 购买当天计为 1 天，最少 1 天。
    - 盈亏 = 卖出合计 − 购买价格，部分卖出时也会体现，表示按全额成本计的账面盈亏。
    """
    purchase = date.fromisoformat(row["purchase_date"])
    sold_dates = [date.fromisoformat(s["sold_date"]) for s in sales]
    closed = bool(row["sold_out"]) and bool(sales)
    end = max(sold_dates) if closed else today
    days_used = max((end - purchase).days, 1)
    daily_cost = round(row["price"] / days_used, 2)

    sale_total = round(sum(s["price"] for s in sales), 2)
    profit = round(sale_total - row["price"], 2) if sales else None
    profit_rate = round(profit / row["price"] * 100, 1) if sales and row["price"] else None

    return {
        "id": row["id"],
        "name": row["name"],
        "price": row["price"],
        "purchase_date": row["purchase_date"],
        "sales": sales,
        "sale_count": len(sales),
        "sale_total": sale_total,
        "sold_out": closed,
        "is_sold": closed,
        "is_partial_sold": bool(sales) and not closed,
        "profit": profit,
        "profit_rate": profit_rate,
        "days_used": days_used,
        "daily_cost": daily_cost,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _check_sale(sale: SaleIn, purchase: date) -> None:
    if sale.sold_date > _today():
        raise HTTPException(status_code=422, detail="卖出日期不能晚于今天")
    if sale.sold_date < purchase:
        raise HTTPException(status_code=422, detail="卖出日期不能早于购买日期")


# ---------------------------------------------------------------- 应用

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    auth.reset_if_requested()
    auth.bootstrap_from_env()
    yield


app = FastAPI(title="物值 Worthly", lifespan=lifespan)


def _sanitize_non_finite(value):
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, dict):
        return {k: _sanitize_non_finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_non_finite(v) for v in value]
    return value


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    return JSONResponse(
        status_code=422,
        content={"detail": jsonable_encoder(_sanitize_non_finite(exc.errors()))},
    )


@app.middleware("http")
async def guard_pages(request: Request, call_next):
    """库里没有账号时强制去注册页；未登录访问首页跳登录页。"""
    path = request.url.path.rstrip("/") or "/"

    if not auth.has_users():
        if path in ("/", "/index.html", "/login.html"):
            return RedirectResponse("/setup.html", status_code=302)
        if path.startswith("/api/") and path not in (
            "/api/auth/status",
            "/api/auth/register",
            "/api/version",
        ):
            return JSONResponse(
                {"detail": "请先注册账号", "code": "setup_required"}, status_code=403
            )
        return await call_next(request)

    if path == "/setup.html":
        return RedirectResponse("/login.html", status_code=302)
    if path in ("/", "/index.html"):
        if not auth.verify_token(request.cookies.get(auth.COOKIE_NAME)):
            return RedirectResponse("/login.html", status_code=302)
    return await call_next(request)


@app.middleware("http")
async def cache_headers(request: Request, call_next):
    """页面与样式脚本每次都回源校验，避免升级后浏览器继续用旧样式。"""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.endswith((".html", ".css", ".js")):
        response.headers["Cache-Control"] = "no-cache"
    return response


# ---------------------------------------------------------------- 登录接口

def _set_session(response: Response, username: str) -> None:
    response.set_cookie(
        auth.COOKIE_NAME,
        auth.create_token(username),
        max_age=auth.session_days() * 86400,
        httponly=True,
        samesite="lax",
        path="/",
    )


@app.get("/api/version")
def app_version():
    """公开接口：当前运行版本，用于核对镜像是否更新。"""
    return {"version": __version__}


@app.get("/api/auth/status")
def auth_status(request: Request):
    """公开接口：是否已注册、当前是否已登录。"""
    registered = auth.has_users()
    username = auth.verify_token(request.cookies.get(auth.COOKIE_NAME)) if registered else None
    return {"registered": registered, "authenticated": bool(username), "username": username}


@app.post("/api/auth/register", status_code=201)
def register(payload: RegisterIn, response: Response):
    """注册第一个账号，成功后直接登录。已有账号时拒绝。"""
    if auth.has_users():
        raise HTTPException(status_code=403, detail="账号已存在，请直接登录")
    try:
        username = auth.create_user(payload.username, payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    _set_session(response, username)
    return {"username": username}


@app.post("/api/auth/login")
def login(payload: LoginIn, request: Request, response: Response):
    if not auth.has_users():
        raise HTTPException(status_code=403, detail="请先注册账号")

    key = auth.client_key(request)
    remain = auth.locked_for(key)
    if remain:
        raise HTTPException(status_code=429, detail=f"尝试次数过多，请 {remain} 秒后再试")
    if not auth.check_credentials(payload.username, payload.password):
        auth.note_failure(key)
        raise HTTPException(status_code=401, detail="账号或密码错误")

    auth.clear_failures(key)
    username = auth.find_username(payload.username) or payload.username.strip()
    _set_session(response, username)
    return {"username": username}


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE_NAME, path="/")
    return {"ok": True}


@app.get("/api/auth/me")
def me(request: Request):
    return {"username": auth.require_auth(request)}


@app.post("/api/auth/password")
def change_password(payload: PasswordIn, request: Request, response: Response):
    username = auth.require_auth(request)
    if not auth.check_credentials(username, payload.current_password):
        raise HTTPException(status_code=400, detail="当前密码不正确")
    try:
        auth.set_password(username, payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    _set_session(response, username)  # 旧会话随密码变更失效，这里重发
    return {"ok": True}


# ---------------------------------------------------------------- 业务接口

api = APIRouter(prefix="/api", dependencies=[Depends(auth.require_auth)])


def _load_item(conn, item_id: int) -> dict:
    row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="物品不存在")
    sales = _group_sales(conn, [item_id]).get(item_id, [])
    return item_to_dict(row, sales, _today())


@api.get("/items", response_model=List[dict])
def list_items():
    """物品列表，按创建时间倒序，含卖出记录。"""
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM items ORDER BY created_at DESC, id DESC").fetchall()
        grouped = _group_sales(conn)
        today = _today()
        return [item_to_dict(row, grouped.get(row["id"], []), today) for row in rows]
    finally:
        conn.close()


@api.post("/items", status_code=201)
def create_item(item: ItemIn):
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO items (name, price, purchase_date, sold_out, created_at, updated_at)"
            " VALUES (?, ?, ?, 0, ?, ?)",
            (item.name, item.price, item.purchase_date.isoformat(), now, now),
        )
        conn.commit()
        return _load_item(conn, cur.lastrowid)
    finally:
        conn.close()


@api.put("/items/{item_id}")
def update_item(item_id: int, item: ItemIn):
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="物品不存在")
        last_sale = conn.execute(
            "SELECT MAX(sold_date) AS d FROM sales WHERE item_id = ?", (item_id,)
        ).fetchone()["d"]
        if last_sale and item.purchase_date > date.fromisoformat(last_sale):
            raise HTTPException(status_code=422, detail="购买日期不能晚于已有的卖出日期")
        conn.execute(
            "UPDATE items SET name = ?, price = ?, purchase_date = ?, updated_at = ? WHERE id = ?",
            (item.name, item.price, item.purchase_date.isoformat(), now, item_id),
        )
        conn.commit()
        return _load_item(conn, item_id)
    finally:
        conn.close()


@api.delete("/items/{item_id}")
def delete_item(item_id: int):
    conn = get_db()
    try:
        row = conn.execute("SELECT id FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="物品不存在")
        conn.execute("DELETE FROM sales WHERE item_id = ?", (item_id,))
        conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@api.post("/items/{item_id}/sales", status_code=201)
def add_sale(item_id: int, sale: SaleIn):
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="物品不存在")
        _check_sale(sale, date.fromisoformat(row["purchase_date"]))
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            "INSERT INTO sales (item_id, sold_date, price, platform, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (item_id, sale.sold_date.isoformat(), sale.price, sale.platform or "", sale.note or "", now),
        )
        if sale.sold_out is not None:
            conn.execute(
                "UPDATE items SET sold_out = ? WHERE id = ?",
                (1 if sale.sold_out else 0, item_id),
            )
        conn.execute("UPDATE items SET updated_at = ? WHERE id = ?", (now, item_id))
        conn.commit()
        return _load_item(conn, item_id)
    finally:
        conn.close()


@api.put("/items/{item_id}/sales/{sale_id}")
def update_sale(item_id: int, sale_id: int, sale: SaleIn):
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="物品不存在")
        exists = conn.execute(
            "SELECT id FROM sales WHERE id = ? AND item_id = ?", (sale_id, item_id)
        ).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail="卖出记录不存在")
        _check_sale(sale, date.fromisoformat(row["purchase_date"]))
        conn.execute(
            "UPDATE sales SET sold_date = ?, price = ?, platform = ?, note = ? WHERE id = ?",
            (sale.sold_date.isoformat(), sale.price, sale.platform or "", sale.note or "", sale_id),
        )
        conn.commit()
        return _load_item(conn, item_id)
    finally:
        conn.close()


@api.delete("/items/{item_id}/sales/{sale_id}")
def delete_sale(item_id: int, sale_id: int):
    conn = get_db()
    try:
        exists = conn.execute(
            "SELECT id FROM sales WHERE id = ? AND item_id = ?", (sale_id, item_id)
        ).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail="卖出记录不存在")
        conn.execute("DELETE FROM sales WHERE id = ?", (sale_id,))
        remaining = conn.execute(
            "SELECT COUNT(*) AS c FROM sales WHERE item_id = ?", (item_id,)
        ).fetchone()["c"]
        if not remaining:
            conn.execute("UPDATE items SET sold_out = 0 WHERE id = ?", (item_id,))
        conn.commit()
        return _load_item(conn, item_id)
    finally:
        conn.close()


@api.put("/items/{item_id}/sold-out")
def set_sold_out(item_id: int, payload: SoldOutIn):
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="物品不存在")
        if payload.sold_out:
            count = conn.execute(
                "SELECT COUNT(*) AS c FROM sales WHERE item_id = ?", (item_id,)
            ).fetchone()["c"]
            if not count:
                raise HTTPException(status_code=422, detail="请先登记至少一条卖出记录")
        conn.execute(
            "UPDATE items SET sold_out = ?, updated_at = ? WHERE id = ?",
            (1 if payload.sold_out else 0, datetime.now().isoformat(timespec="seconds"), item_id),
        )
        conn.commit()
        return _load_item(conn, item_id)
    finally:
        conn.close()


@api.get("/stats")
def stats():
    """成本概览与盈亏统计。无数据时返回全 0 值。"""
    today = _today()
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM items").fetchall()
        if not rows:
            return {
                "total_items": 0,
                "total_price": 0,
                "avg_days_used": 0,
                "total_days": 0,
                "avg_daily_cost": 0.0,
                "sold_count": 0,
                "holding_count": 0,
                "partial_count": 0,
                "total_sale_proceeds": 0,
                "total_profit": 0,
                "profit_rate": 0.0,
            }

        grouped = _group_sales(conn)
        items = [item_to_dict(row, grouped.get(row["id"], []), today) for row in rows]
        total_items = len(items)
        total_price = round(sum(it["price"] for it in items), 2)
        total_days = sum(it["days_used"] for it in items)
        avg_days_used = round(total_days / total_items, 2)
        avg_daily_cost = round(total_price / total_days, 2) if total_days else 0.0

        with_sales = [it for it in items if it["sale_count"]]
        sold = [it for it in items if it["sold_out"]]
        total_sale_proceeds = round(sum(it["sale_total"] for it in with_sales), 2)
        sold_cost = sum(it["price"] for it in with_sales)
        total_profit = round(total_sale_proceeds - sold_cost, 2)
        profit_rate = round(total_profit / sold_cost * 100, 1) if sold_cost else 0.0

        return {
            "total_items": total_items,
            "total_price": total_price,
            "avg_days_used": avg_days_used,
            "total_days": total_days,
            "avg_daily_cost": avg_daily_cost,
            "sold_count": len(sold),
            "holding_count": total_items - len(sold),
            "partial_count": len([it for it in items if it["is_partial_sold"]]),
            "total_sale_proceeds": total_sale_proceeds,
            "total_profit": total_profit,
            "profit_rate": profit_rate,
        }
    finally:
        conn.close()


app.include_router(api)

# 前端静态资源托管（API 路由已注册在前，挂载在后）
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
