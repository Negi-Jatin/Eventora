import argparse
from getpass import getpass

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth.routes import Credentials
from app.auth.service import DuplicateEmailError, register_user
from app.database import database_url


def main() -> None:
    parser = argparse.ArgumentParser(description="Create an admin account.")
    parser.add_argument("email")
    args = parser.parse_args()
    try:
        credentials = Credentials(email=args.email, password=getpass("Admin password: "))
    except ValidationError:
        parser.error("Enter a valid email and a password of 8 to 128 characters.")

    engine = create_engine(database_url())
    try:
        with Session(engine) as session:
            register_user(
                session,
                credentials.email,
                credentials.password.get_secret_value(),
                role="admin",
            )
    except DuplicateEmailError:
        parser.error("An account with this email already exists.")
    finally:
        engine.dispose()
    print("Admin account created.")


if __name__ == "__main__":
    main()
