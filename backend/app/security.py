"""密码加盐哈希与 JWT 令牌（FR-01 / NFR-03）。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import bcrypt
import jwt

from .config import get_settings

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    # bcrypt 自带随机盐；截断到 72 字节以符合 bcrypt 限制
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode("ascii"))
    except ValueError:
        return False


def _encode(payload: Dict[str, Any], expires: timedelta) -> str:
    now = datetime.now(timezone.utc)
    body = {**payload, "iat": now, "exp": now + expires}
    return jwt.encode(body, get_settings().secret_key, algorithm=ALGORITHM)


def create_access_token(user_id: int) -> str:
    s = get_settings()
    return _encode({"sub": str(user_id), "type": "access"}, timedelta(minutes=s.access_token_minutes))


def create_refresh_token(user_id: int, token_version: int) -> str:
    s = get_settings()
    return _encode(
        {"sub": str(user_id), "type": "refresh", "ver": token_version},
        timedelta(days=s.refresh_token_days),
    )


def decode_token(token: str, expected_type: str) -> Dict[str, Any]:
    """解码并校验类型；失败抛出 jwt.PyJWTError。"""
    data = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
    if data.get("type") != expected_type:
        raise jwt.InvalidTokenError("wrong token type")
    return data
