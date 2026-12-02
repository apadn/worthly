"""物值 Worthly - FastAPI 后端入口与接口。"""
import math
import os
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator

from .database import get_db, init_db

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


# ---------------------------------------------------------------- 数据模型

class ItemIn(BaseModel):
    """新增/编辑物品的入参。已卖出时可附带卖出日期与卖出价格。"""
    name: str = Field(min_length=1, description="物品名称")
    price: float = Field(gt=0, allow_inf_nan=False, description="购买价格")
    purchase_date: date = Field(description="购买日期")
    sold_date: Optional[date] = Field(default=None, description="卖出日期，未卖出为空")
    sale_price: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False, description="卖出价格，未卖出为空")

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

    @model_validator(mode="after")
    def check_sale(self):
        has_date = self.sold_date is not None
        has_price = self.sale_price is not None
        if has_date != has_price:
            raise ValueError("卖出日期与卖出价格需同时填写")
        if has_date:
            if self.sold_date > date.today():
                raise ValueError("卖出日期不能晚于今天")
            if self.sold_date < self.purchase_date:
                raise ValueError("卖出日期不能早于购买日期")
        return self


# ---------------------------------------------------------------- 计算逻辑

def calc_fields(row, today: date):
    """根据日期计算已使用天数与日均使用成本。

    - 已卖出：截止到卖出日期；未卖出：截止到今天。
    - 购买当天计为 1 天，最少 1 天。
    - daily_cost = price / days_used，保留 2 位小数。
    """
    purchase = date.fromisoformat(row["purchase_date"])
    end = date.fromisoformat(row["sold_date"]) if row["sold_date"] else today
    days_used = max((end - purchase).days, 1)
    daily_cost = round(row["price"] / days_used, 2)
    return days_used, daily_cost


def item_to_dict(row, today: date) -> dict:
    days_used, daily_cost = calc_fields(row, today)
    is_sold = row["sold_date"] is not None
    profit = None
    profit_rate = None
    if is_sold:
        profit = round(row["sale_price"] - row["price"], 2)
        profit_rate = round(profit / row["price"] * 100, 1)
    return {
        "id": row["id"],
        "name": row["name"],
        "price": row["price"],
        "purchase_date": row["purchase_date"],
        "sold_date": row["sold_date"],
        "sale_price": row["sale_price"],
        "is_sold": is_sold,
        "profit": profit,
        "profit_rate": profit_rate,
        "days_used": days_used,
        "daily_cost": daily_cost,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


# ---------------------------------------------------------------- 应用

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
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


@app.get("/api/items", response_model=List[dict])
def list_items():
    """物品列表，按创建时间倒序。"""
    today = date.today()
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT * FROM items ORDER BY created_at DESC, id DESC"
        ).fetchall()
        return [item_to_dict(row, today) for row in rows]
    finally:
        conn.close()


@app.post("/api/items", status_code=201)
def create_item(item: ItemIn):
    now = datetime.now().isoformat(timespec="seconds")
    sold_date = item.sold_date.isoformat() if item.sold_date else None
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO items (name, price, purchase_date, sold_date, sale_price, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (item.name, item.price, item.purchase_date.isoformat(), sold_date, item.sale_price, now, now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM items WHERE id = ?", (cur.lastrowid,)).fetchone()
        return item_to_dict(row, date.today())
    finally:
        conn.close()


@app.put("/api/items/{item_id}")
def update_item(item_id: int, item: ItemIn):
    now = datetime.now().isoformat(timespec="seconds")
    sold_date = item.sold_date.isoformat() if item.sold_date else None
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="物品不存在")
        conn.execute(
            "UPDATE items SET name = ?, price = ?, purchase_date = ?, sold_date = ?,"
            " sale_price = ?, updated_at = ? WHERE id = ?",
            (item.name, item.price, item.purchase_date.isoformat(), sold_date, item.sale_price, now, item_id),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return item_to_dict(row, date.today())
    finally:
        conn.close()


@app.delete("/api/items/{item_id}")
def delete_item(item_id: int):
    conn = get_db()
    try:
        row = conn.execute("SELECT id FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="物品不存在")
        conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        conn.commit()
        return {"ok": True}
    finally:
        conn.close()


@app.get("/api/stats")
def stats():
    """成本概览与盈亏统计。无数据时返回全 0 值。"""
    today = date.today()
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
                "total_sale_proceeds": 0,
                "total_profit": 0,
                "profit_rate": 0.0,
            }
        total_items = len(rows)
        total_price = round(sum(row["price"] for row in rows), 2)
        total_days = sum(calc_fields(row, today)[0] for row in rows)
        avg_days_used = round(total_days / total_items, 2)
        avg_daily_cost = round(total_price / total_days, 2)

        sold = [row for row in rows if row["sold_date"] is not None]
        holding = [row for row in rows if row["sold_date"] is None]
        sold_cost = sum(row["price"] for row in sold)
        total_sale_proceeds = round(sum(row["sale_price"] for row in sold), 2)
        total_profit = round(total_sale_proceeds - sold_cost, 2)
        profit_rate = round(total_profit / sold_cost * 100, 1) if sold_cost else 0.0

        return {
            "total_items": total_items,
            "total_price": total_price,
            "avg_days_used": avg_days_used,
            "total_days": total_days,
            "avg_daily_cost": avg_daily_cost,
            "sold_count": len(sold),
            "holding_count": len(holding),
            "total_sale_proceeds": total_sale_proceeds,
            "total_profit": total_profit,
            "profit_rate": profit_rate,
        }
    finally:
        conn.close()


# 前端静态资源托管（API 路由已注册在前，挂载在后）
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
