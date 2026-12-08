from __future__ import annotations

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import Clothes, User
from .security import decode_token

bearer = HTTPBearer(auto_error=False)


def _unauthorized(detail: str = "未登录或登录已过期") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    cred: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if cred is None or cred.scheme.lower() != "bearer":
        raise _unauthorized()
    try:
        data = decode_token(cred.credentials, "access")
        user_id = int(data["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise _unauthorized()
    user = db.get(User, user_id)
    if user is None:
        raise _unauthorized()
    return user


def get_owned_clothes(clothes_id: int, user: User, db: Session) -> Clothes:
    """只返回属于当前用户的衣物；他人数据一律按 404 处理，避免泄露存在性。"""
    item = db.get(Clothes, clothes_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(status_code=404, detail="衣物不存在")
    return item
