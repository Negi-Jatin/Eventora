from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr
from sqlalchemy.orm import Session

from app.auth.service import DuplicateEmailError, authenticate_user, register_user
from app.auth.tokens import issue_access_token
from app.database import get_session
from app.models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(max_length=254)
    password: SecretStr = Field(min_length=8, max_length=128)


class RegisteredUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    role: Literal["user", "admin"]


class AccessToken(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    role: Literal["user", "admin"]


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=RegisteredUser)
def register(
    registration: Credentials,
    session: Annotated[Session, Depends(get_session)],
) -> User:
    try:
        return register_user(
            session, registration.email, registration.password.get_secret_value()
        )
    except DuplicateEmailError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from error


@router.post("/login", response_model=AccessToken)
def login(
    credentials: Credentials,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> AccessToken:
    user = authenticate_user(session, credentials.email, credentials.password.get_secret_value())
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password."
        )
    return AccessToken(
        access_token=issue_access_token(user, request.app.state.jwt_secret),
        role=user.role,
    )
