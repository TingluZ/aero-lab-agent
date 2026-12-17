import bcrypt


def hash_password(password: str) -> str:
    """Encrypt the password"""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, hashed_password: str) -> bool:
    """Verify the password"""
    return bcrypt.checkpw(password.encode("utf-8"), hashed_password.encode("utf-8"))
