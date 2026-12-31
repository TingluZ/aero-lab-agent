"""Create an account from the command line, e.g. the first admin of a fresh deployment.

    cd backend
    uv run python scripts/create_user.py <username> --admin      # asks for the password

With sign-up closed (SIGNUP_OPEN=false, the default), accounts come from here or from an
admin's Users page. Uses DATABASE_URL like the app. For the hosted database, paste its
connection string at a hidden prompt so it stays out of the shell history:

    read -rs DATABASE_URL && export DATABASE_URL
    uv run python scripts/create_user.py <username> --admin
"""

import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# The app's settings require a JWT key, which creating an account doesn't use: let the script
# run with only DATABASE_URL set, e.g. against the hosted database from a laptop.
os.environ.setdefault("JWT_SECRET_KEY", "create-user-script-does-not-sign-tokens")

from app.database import SessionLocal  # noqa: E402
from app.schemas.user import UserCreateRequest  # noqa: E402
from app.services import user_service  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("username")
    parser.add_argument("--name", help="display name (default: the username)")
    parser.add_argument("--admin", action="store_true", help="give the account the admin role")
    args = parser.parse_args()

    password = getpass.getpass("Password (8+ characters): ")
    if password != getpass.getpass("Again: "):
        sys.exit("Passwords differ.")
    data = UserCreateRequest(
        username=args.username,
        password=password,
        name=args.name,
        role="admin" if args.admin else "user",
    )
    with SessionLocal() as db:
        user = user_service.create_user(db, data)
    print(f"Created {user.role} account {user.username!r} (id {user.id}).")


if __name__ == "__main__":
    main()
