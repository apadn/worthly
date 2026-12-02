"""物值 Worthly - SQLite 数据库层。

数据库文件路径由环境变量 DATA_DIR 控制（默认 ./data），容器部署时由
docker-compose 挂载卷并设置 DATA_DIR=/data 实现持久化。

数据表：
- users  账号（用户名、密码摘要、创建时间）
- items  物品（名称、购买价、购买日期、是否已全部卖出）
- sales  卖出记录（一件物品可有多条：分次卖出、配件单卖、二手平台）
- meta   内部标记（用于一次性数据迁移）
"""
import os
import sqlite3
from datetime import datetime


def get_db_path() -> str:
    """返回数据库文件绝对路径，并确保目录存在。"""
    data_dir = os.environ.get("DATA_DIR", "./data")
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, "digital_items.db")


def get_db() -> sqlite3.Connection:
    """创建数据库连接（每请求一个，行以 Row 形式访问）。"""
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    """建表，并为旧库补齐字段 / 迁移旧的单条卖出信息。"""
    conn = get_db()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_name ON users (username COLLATE NOCASE)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                price REAL NOT NULL,
                purchase_date TEXT NOT NULL,
                sold_out INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER NOT NULL,
                sold_date TEXT NOT NULL,
                price REAL NOT NULL,
                platform TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (item_id) REFERENCES items (id) ON DELETE CASCADE
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sales_item ON sales (item_id)")
        conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")

        # 兼容旧版本数据库：缺列时自动补充
        cols = {row[1] for row in conn.execute("PRAGMA table_info(items)")}
        for column, ddl in (
            ("sold_date", "TEXT"),
            ("sale_price", "REAL"),
            ("sold_out", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if column not in cols:
                conn.execute(f"ALTER TABLE items ADD COLUMN {column} {ddl}")

        _migrate_legacy_sales(conn)
        conn.commit()
    finally:
        conn.close()


def _migrate_legacy_sales(conn: sqlite3.Connection) -> None:
    """把旧库 items.sold_date / sale_price 迁移成一条卖出记录（一次性）。"""
    done = conn.execute("SELECT value FROM meta WHERE key = 'sales_migrated'").fetchone()
    if done:
        return

    rows = conn.execute(
        "SELECT id, sold_date, sale_price FROM items WHERE sold_date IS NOT NULL"
    ).fetchall()
    now = datetime.now().isoformat(timespec="seconds")
    for row in rows:
        exists = conn.execute(
            "SELECT 1 FROM sales WHERE item_id = ? LIMIT 1", (row["id"],)
        ).fetchone()
        if exists or row["sale_price"] is None:
            continue
        conn.execute(
            "INSERT INTO sales (item_id, sold_date, price, platform, note, created_at)"
            " VALUES (?, ?, ?, '', '', ?)",
            (row["id"], row["sold_date"], row["sale_price"], now),
        )
        conn.execute("UPDATE items SET sold_out = 1 WHERE id = ?", (row["id"],))

    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('sales_migrated', '1')")
