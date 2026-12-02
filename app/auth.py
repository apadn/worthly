"""物值 Worthly - 账号、登录会话与登录限流。

账号保存在 SQLite 的 users 表：库里没有账号时，打开页面会被强制跳到注册页，
注册完成后用该账号登录。密码只存 PBKDF2-HMAC-SHA256 加随机盐的摘要。

- 会话为 HMAC 签名 cookie，密钥在数据目录 .session_secret，改密码后旧会话失效。
- 兼容旧部署：设置了 WORTHLY_USER 与 WORTHLY_PASSWORD 且库里还没有账号时，
  启动按环境变量建号，不再走注册页。
- WORTHLY_RESET_PASSWORD=1 启动会清空账号（忘记密码时用），重新走注册。
"""
import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
import time
from typing import Optional

from fastapi import HTTPException, Request

COOKIE_NAME = "worthly_session"
DEFAULT_SESSION_DAYS = 30
MAX_FAILURES = 5
LOCK_SECONDS = 60
PBKDF2_ROUNDS = 200_000
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-\u4e00-\u9fa5]{2,32}$")
PASSWORD_MIN = 8
PASSWORD_MAX = 128

_logger = logging.getLogger("worthly.auth")
_user_cache = {}
_secret_cache = {}
_attempts = {}


# ---------------------------------------------------------------- 配置

def session_days() -> int:
    try:
        return max(int(os.environ.get("WORTHLY_SESSION_DAYS", "")), 1)
    except ValueError:
        return DEFAULT_SESSION_DAYS


def _data_dir() -> str:
    from .database import get_db_path

    return os.path.dirname(os.path.abspath(get_db_path()))


def _db_key() -> str:
    from .database import get_db_path

    return os.path.abspath(get_db_path())


# ---------------------------------------------------------------- 口令

def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt, digest = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), _unb64(salt), int(rounds))
        return hmac.compare_digest(calc, _unb64(digest))
    except (ValueError, TypeError):
        return False


def validate_username(username: str) -> str:
    username = (username or "").strip()
    if not USERNAME_RE.match(username):
        raise ValueError("账号需 2–32 位，可用中英文、数字、下划线、点或短横线")
    return username


def validate_password(password: str) -> str:
    if len(password or "") < PASSWORD_MIN:
        raise ValueError(f"密码至少 {PASSWORD_MIN} 位")
    if len(password) > PASSWORD_MAX:
        raise ValueError(f"密码不能超过 {PASSWORD_MAX} 位")
    return password


# ---------------------------------------------------------------- 账号存取

def _row(username: str):
    from .database import get_db

    conn = get_db()
    try:
        return conn.execute(
            "SELECT * FROM users WHERE username = ? COLLATE NOCASE", (username.strip(),)
        ).fetchone()
    finally:
        conn.close()


def find_username(username: str) -> Optional[str]:
    """按登录名取库中保存的写法（大小写不敏感）。"""
    row = _row(username)
    return row["username"] if row else None


def has_users() -> bool:
    """库里是否已有账号（结果按数据库文件缓存）。"""
    key = _db_key()
    if key in _user_cache:
        return _user_cache[key]

    from .database import get_db

    conn = get_db()
    try:
        exists = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None
    finally:
        conn.close()
    _user_cache[key] = exists
    return exists


def invalidate_cache() -> None:
    _user_cache.clear()


def create_user(username: str, password: str) -> str:
    """注册第一个账号；已有账号时拒绝。"""
    username = validate_username(username)
    validate_password(password)
    if has_users():
        raise ValueError("账号已存在，请直接登录")

    from .database import get_db

    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
            (username, hash_password(password), time.strftime("%Y-%m-%dT%H:%M:%S")),
        )
        conn.commit()
    finally:
        conn.close()
    _user_cache[_db_key()] = True
    return username


def set_password(username: str, password: str) -> None:
    validate_password(password)
    from .database import get_db

    conn = get_db()
    try:
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE username = ? COLLATE NOCASE",
            (hash_password(password), username.strip()),
        )
        conn.commit()
    finally:
        conn.close()


def reset_users() -> None:
    """清空账号，回到注册状态。"""
    from .database import get_db

    conn = get_db()
    try:
        conn.execute("DELETE FROM users")
        conn.commit()
    finally:
        conn.close()
    invalidate_cache()


def bootstrap_from_env() -> None:
    """旧部署兼容：环境变量给了账号密码而库里没有账号时，按环境变量建号。"""
    if has_users():
        return
    username = (os.environ.get("WORTHLY_USER") or "").strip()
    password = os.environ.get("WORTHLY_PASSWORD") or ""
    if not username or not password:
        return
    try:
        create_user(username, password)
        _logger.warning("已按 WORTHLY_USER 创建初始账号 %s", username)
    except ValueError as exc:
        _logger.warning("按环境变量创建账号失败：%s", exc)


def reset_if_requested() -> None:
    if os.environ.get("WORTHLY_RESET_PASSWORD", "").strip().lower() in ("1", "true", "yes", "on"):
        reset_users()
        _logger.warning("已按 WORTHLY_RESET_PASSWORD 清空账号，请重新打开页面注册")


# ---------------------------------------------------------------- 签名

def _secret() -> bytes:
    path = os.path.join(_data_dir(), ".session_secret")
    cached = _secret_cache.get(path)
    if cached:
        return cached

    secret = b""
    if os.path.exists(path):
        try:
            with open(path, "rb") as fh:
                secret = fh.read(64).strip()
        except OSError:
            secret = b""
    if not secret:
        secret = secrets.token_bytes(32)
        with open(path, "wb") as fh:
            fh.write(secret)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    _secret_cache[path] = secret
    return secret


def _password_tag(stored_hash: str) -> str:
    """口令指纹，改密码后旧令牌自动失效。"""
    return hashlib.sha256(stored_hash.encode("utf-8")).hexdigest()[:16]


def create_token(username: str) -> str:
    row = _row(username)
    if row is None:
        raise ValueError("账号不存在")
    expires = int(time.time()) + session_days() * 86400
    payload = f"{row['username']}|{expires}|{_password_tag(row['password_hash'])}".encode("utf-8")
    signature = hmac.new(_secret(), payload, hashlib.sha256).digest()
    return f"{_b64(payload)}.{_b64(signature)}"


def verify_token(token: Optional[str]) -> Optional[str]:
    """校验会话，返回账号名；无效返回 None。"""
    if not token or "." not in token:
        return None
    body, _, signature = token.partition(".")
    try:
        payload = _unb64(body)
        given = _unb64(signature)
    except (ValueError, TypeError):
        return None

    expected = hmac.new(_secret(), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(given, expected):
        return None

    try:
        user, expires, tag = payload.decode("utf-8").split("|")
        expires_at = int(expires)
    except (UnicodeDecodeError, ValueError):
        return None
    if expires_at < int(time.time()):
        return None

    row = _row(user)
    if row is None or tag != _password_tag(row["password_hash"]):
        return None
    return row["username"]


# ---------------------------------------------------------------- 登录

def check_credentials(username: str, password: str) -> bool:
    row = _row(username)
    if row is None:
        # 账号不存在时也走一次哈希，避免用响应时间判断账号是否存在
        verify_password(password, hash_password("placeholder"))
        return False
    return verify_password(password, row["password_hash"])


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def locked_for(key: str) -> int:
    _, locked_until = _attempts.get(key, (0, 0.0))
    remain = locked_until - time.time()
    return int(remain) + 1 if remain > 0 else 0


def note_failure(key: str) -> None:
    count, _ = _attempts.get(key, (0, 0.0))
    count += 1
    locked_until = time.time() + LOCK_SECONDS if count >= MAX_FAILURES else 0.0
    _attempts[key] = (count, locked_until)


def clear_failures(key: str) -> None:
    _attempts.pop(key, None)


def require_auth(request: Request) -> str:
    username = verify_token(request.cookies.get(COOKIE_NAME))
    if not username:
        raise HTTPException(status_code=401, detail="请先登录")
    return username
