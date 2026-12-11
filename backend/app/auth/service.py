import sqlite3

from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import User

password_hasher = PasswordHash.recommended()
dummy_password_hash = password_hasher.hash("dummy password for unknown accounts")


class DuplicateEmailError(Exception):
    pass


def register_user(
    session: Session, email: str, password: str, *, role: str = "user"
) -> User:
    user = User(
        email=email.lower(),
        password_hash=password_hasher.hash(password),
        role=role,
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if getattr(error.orig, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise DuplicateEmailError from error
        raise
    return user


def authenticate_user(session: Session, email: str, password: str) -> User | None:
    user = session.scalar(select(User).where(User.email == email.lower()))
    if user is None:
        password_hasher.verify(password, dummy_password_hash)
        return None
    if password_hasher.verify(password, user.password_hash):
        return user
    return None
