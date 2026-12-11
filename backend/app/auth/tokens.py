import os
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import User

ALGORITHM = "HS256"
bearer_scheme = HTTPBearer(auto_error=False)


def signing_key() -> str:
    secret = os.environ.get("BOOKING_JWT_SECRET", token_urlsafe(32))
    if len(secret.encode()) < 32:
        raise ValueError("BOOKING_JWT_SECRET must be at least 32 bytes.")
    return secret


def issue_access_token(user: User, secret: str) -> str:
    return jwt.encode(
        {"sub": str(user.id), "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
        secret,
        algorithm=ALGORITHM,
    )


def require_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: Annotated[Session, Depends(get_session)],
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Valid bearer token required.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        claims = jwt.decode(
            credentials.credentials,
            request.app.state.jwt_secret,
            algorithms=[ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as error:
        raise unauthorized from error
    user = session.get(User, user_id)
    if user is None:
        raise unauthorized
    return user


def require_admin(user: Annotated[User, Depends(require_user)]) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required.")
    return user
