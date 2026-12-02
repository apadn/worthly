"""物值 Worthly - 单账号登录、session 令牌与登录限流。

账号由环境变量配置：
- WORTHLY_USER     登录名，默认 admin
- WORTHLY_PASSWORD 登录密码；未设置时每次启动生成临时密码并打印到日志
- WORTHLY_SESSION_DAYS 登录有效期（天），默认 30

令牌为 HMAC-SHA256 签名的 cookie，密钥存放在数据目录的 .session_secret，
修改密码后旧令牌自动失效。
"""
import base64
import hashlib
import hmac
import logging
import os
import secrets
import time
from typing import Optional

from fastapi import HTTPException, Request

COOKIE_NAME = "worthly_session"
DEFAULT_USER = "admin"
DEFAULT_SESSION_DAYS = 30
MAX_FAILURES = 5
LOCK_SECONDS = 60

_logger = logging.getLogger("worthly.auth")
_fallback_password: Optional[str] = None
_secret_cache = {}
_attempts = {}


# ---------------------------------------------------------------- 配置

def session_days() -> int:
    try:
        return max(int(os.environ.get("WORTHLY_SESSION_DAYS", "")), 1)
    except ValueError:
        return DEFAULT_SESSION_DAYS


def configured_user() -> str:
    return (os.environ.get("WORTHLY_USER") or "").strip() or DEFAULT_USER


def configured_password() -> str:
    """读取 WORTHLY_PASSWORD，未配置时生成临时密码并写入日志。"""
    global _fallback_password
    password = os.environ.get("WORTHLY_PASSWORD") or ""
    if password:
        return password
    if _fallback_password is None:
        _fallback_password = secrets.token_urlsafe(9)
        _logger.warning(
            "未设置 WORTHLY_PASSWORD，本次启动的临时登录密码为 %s（重启后失效）",
            _fallback_password,
        )
    return _fallback_password


# ---------------------------------------------------------------- 签名

def _data_dir() -> str:
    from .database import get_db_path

    return os.path.dirname(os.path.abspath(get_db_path()))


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


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _password_tag() -> str:
    """密码指纹，密码变更后旧令牌失效。"""
    return hashlib.sha256(configured_password().encode("utf-8")).hexdigest()[:16]


def create_token() -> str:
    expires = int(time.time()) + session_days() * 86400
    payload = f"{configured_user()}|{expires}|{_password_tag()}".encode("utf-8")
    signature = hmac.new(_secret(), payload, hashlib.sha256).digest()
    return f"{_b64(payload)}.{_b64(signature)}"


def verify_token(token: Optional[str]) -> bool:
    if not token or "." not in token:
        return False
    body, _, signature = token.partition(".")
    try:
        payload = _unb64(body)
        given = _unb64(signature)
    except (ValueError, TypeError):
        return False

    expected = hmac.new(_secret(), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(given, expected):
        return False

    try:
        user, expires, tag = payload.decode("utf-8").split("|")
        expires_at = int(expires)
    except (UnicodeDecodeError, ValueError):
        return False
    if user != configured_user() or tag != _password_tag():
        return False
    return expires_at >= int(time.time())


# ---------------------------------------------------------------- 登录

def check_credentials(username: str, password: str) -> bool:
    user_ok = hmac.compare_digest(username.strip().encode("utf-8"), configured_user().encode("utf-8"))
    pass_ok = hmac.compare_digest(password.encode("utf-8"), configured_password().encode("utf-8"))
    return user_ok and pass_ok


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
    if not verify_token(request.cookies.get(COOKIE_NAME)):
        raise HTTPException(status_code=401, detail="请先登录")
    return configured_user()
