"""Create an account from the command line, e.g. the first admin of a fresh deployment.

    cd backend
    uv run python scripts/create_user.py <username> --admin      # asks for the password

With sign-up closed (SIGNUP_OPEN=false, the default), accounts come from here or from an
admin's Users page. Uses DATABASE_URL like the app.
"""

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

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
