"""Guest sessions for the public demo (decision 0023).

"Try as guest" creates an anonymous account with role "guest". Guests own their studies exactly
like any account, so the existing owner checks keep each guest's studies and cases private. Guest
accounts, with their studies and predicted fields, are deleted after GUEST_RETENTION_DAYS.
"""

import json
import logging
import secrets
import urllib.parse
import urllib.request

from sqlalchemy.orm import Session

from app.common.exceptions import BusinessException
from app.config import settings
from app.models.study import Study
from app.models.user import User
from app.services import usage_service
from app.utils.password import hash_password

log = logging.getLogger(__name__)

TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def verify_turnstile(token: str | None, ip: str | None) -> None:
    """Check a Cloudflare Turnstile token. Skipped when no secret is configured."""
    if not settings.TURNSTILE_SECRET_KEY:
        return
    if not token:
        raise BusinessException(message="Please complete the bot check first.", code=400)
    form = {"secret": settings.TURNSTILE_SECRET_KEY, "response": token}
    if ip:
        form["remoteip"] = ip
    req = urllib.request.Request(
        TURNSTILE_VERIFY_URL, data=urllib.parse.urlencode(form).encode(), method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as res:  # noqa: S310 (fixed https host)
            outcome = json.loads(res.read())
    except OSError as exc:
        log.warning("Turnstile verification failed to connect: %s", exc)
        raise BusinessException(message="The bot check could not be verified. Try again.") from exc
    if not outcome.get("success"):
        raise BusinessException(
            message="The bot check failed. Reload the page and try again.", code=400
        )


def create_guest(db: Session, ip_hash: str | None) -> User:
    usage_service.check_guest_signup(db, ip_hash)
    purge_expired_guests(db)
    user = User(
        username=f"guest-{secrets.token_hex(6)}",
        # nobody knows this password: a guest signs in only with the token issued now
        password=hash_password(secrets.token_urlsafe(24)),
        name="Guest",
        role="guest",
        status=1,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    usage_service.record(db, user, "guest", ip_hash)
    return user


def purge_expired_guests(db: Session) -> int:
    """Delete guest accounts older than the retention period, with their studies and the field
    files of their predictions. Usage rows stay (user_id becomes NULL) so counts and costs hold."""
    expired = (
        db.query(User)
        .filter(User.role == "guest", User.create_time < usage_service.guest_cutoff())
        .all()
    )
    for user in expired:
        for study in db.query(Study).filter(Study.owner_id == user.id):
            for case in study.cases:
                for result in case.results:
                    if result.fields_path:
                        (settings.FIELDS_DIR / result.fields_path).unlink(missing_ok=True)
            db.delete(study)
        db.delete(user)
    if expired:
        db.commit()
    return len(expired)
