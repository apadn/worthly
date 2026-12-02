"""物值 Worthly - SQLite 数据库层。

数据库文件路径由环境变量 DATA_DIR 控制（默认 ./data），容器部署时由
docker-compose 挂载卷并设置 DATA_DIR=/data 实现持久化。
"""
import os
import sqlite3


def get_db_path() -> str:
    """返回数据库文件绝对路径，并确保目录存在。"""
    data_dir = os.environ.get("DATA_DIR", "./data")
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, "digital_items.db")


def get_db() -> sqlite3.Connection:
    """创建数据库连接（每请求一个，行以 Row 形式访问）。"""
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """初始化数据表，并为旧库补齐新增字段（卖出日期 / 卖出价格）。"""
    conn = get_db()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                price REAL NOT NULL,
                purchase_date TEXT NOT NULL,
                sold_date TEXT,
                sale_price REAL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        # 兼容旧版本数据库：缺列时自动补充
        cols = {row[1] for row in conn.execute("PRAGMA table_info(items)")}
        if "sold_date" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN sold_date TEXT")
        if "sale_price" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN sale_price REAL")
        conn.commit()
    finally:
        conn.close()
