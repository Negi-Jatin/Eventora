import sqlite3

from pwdlib import PasswordHash
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import User

password_hasher = PasswordHash.recommended()


class DuplicateEmailError(Exception):
    pass


def register_user(session: Session, email: str, password: str) -> User:
    user = User(
        email=email.lower(),
        password_hash=password_hasher.hash(password),
        role="user",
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
