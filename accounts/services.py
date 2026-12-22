"""
Business logic for user accounts.

Views call these functions; they never receive the request object, so the same
rules apply from views, management commands and tests.
"""
import hashlib
import logging
import secrets
import string

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import DatabaseError, transaction

from .models import Role

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Account creation
# ---------------------------------------------------------------------------
TEMP_PASSWORD_LENGTH = 12


def generate_temporary_password(length=TEMP_PASSWORD_LENGTH):
    """Random password with at least one lower-case letter, upper-case letter, digit and symbol."""
    symbols = "@#$%&*!"
    alphabet = string.ascii_letters + string.digits + symbols
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(length))
        if (
            any(c.islower() for c in password)
            and any(c.isupper() for c in password)
            and any(c.isdigit() for c in password)
            and any(c in symbols for c in password)
        ):
            return password


@transaction.atomic
def create_user_account(*, username, email, first_name, last_name, role):
    """
    Create a login account with a temporary password.

    The user must change the password at first login. Returns (user, temporary_password);
    show the password to the creator once and never store it anywhere else.
    """
    if role not in Role.values:
        raise ValueError(f"Unknown role: {role}")
    temporary_password = generate_temporary_password()
    user = get_user_model().objects.create_user(
        username=username,
        email=email.lower(),
        password=temporary_password,
        first_name=first_name,
        last_name=last_name,
        role=role,
        must_change_password=True,
    )
    return user, temporary_password


def reset_to_temporary_password(user):
    """Used by an administrator when a user cannot use the email reset link."""
    temporary_password = generate_temporary_password()
    user.set_password(temporary_password)
    user.must_change_password = True
    user.save(update_fields=["password", "must_change_password", "updated_at"])
    return temporary_password


def set_account_active(user, active, acting_user):
    """Activate or deactivate a login. Users cannot deactivate themselves."""
    if user.pk == acting_user.pk and not active:
        raise ValueError("You cannot deactivate your own account.")
    user.is_active = active
    user.save(update_fields=["is_active", "updated_at"])
    return user


# ---------------------------------------------------------------------------
# Login throttling (brute-force protection)
# ---------------------------------------------------------------------------
MAX_FAILED_LOGINS = 5
LOCKOUT_SECONDS = 15 * 60


def _attempt_key(identifier, ip_address):
    raw = f"{(identifier or '').strip().lower()}|{ip_address or ''}"
    return "login-fail:" + hashlib.sha256(raw.encode()).hexdigest()


# If the cache cannot be reached (for example the database cache table was never
# created), the lockout is skipped and the error is logged, rather than refusing
# every login. The lockout is a second line of defence behind strong passwords;
# an unavailable cache must not lock the whole company out of the portal.
CACHE_ERRORS = (DatabaseError, ConnectionError, OSError)


def is_login_locked(identifier, ip_address):
    try:
        return cache.get(_attempt_key(identifier, ip_address), 0) >= MAX_FAILED_LOGINS
    except CACHE_ERRORS:
        logger.exception("Login lockout cache unavailable; lockout check skipped.")
        return False


def record_failed_login(identifier, ip_address):
    key = _attempt_key(identifier, ip_address)
    try:
        if cache.add(key, 1, LOCKOUT_SECONDS):
            return 1
        try:
            return cache.incr(key)
        except ValueError:  # key expired between add() and incr()
            cache.set(key, 1, LOCKOUT_SECONDS)
            return 1
    except CACHE_ERRORS:
        logger.exception("Login lockout cache unavailable; failed attempt not counted.")
        return 0


def clear_failed_logins(identifier, ip_address):
    try:
        cache.delete(_attempt_key(identifier, ip_address))
    except CACHE_ERRORS:
        logger.exception("Login lockout cache unavailable; counter not cleared.")


# ---------------------------------------------------------------------------
# Usernames and account-management rights
# ---------------------------------------------------------------------------
def suggest_username(first_name, last_name):
    """'Asha', 'Verma' -> 'asha.verma', or 'asha.verma2' if taken."""
    import re
    import unicodedata

    def clean(text):
        text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9]", "", text.lower())

    base = ".".join(part for part in (clean(first_name), clean(last_name)) if part)[:25] or "user"
    User = get_user_model()
    candidate, number = base, 1
    while User.objects.filter(username__iexact=candidate).exists():
        number += 1
        candidate = f"{base}{number}"
    return candidate


def can_manage_account(acting_user, target_user):
    """
    Whether acting_user may change target_user's login details (name, email,
    password, active flag).

    Super Admins manage everyone. HR Administrators manage Employee-role accounts
    only: otherwise an HR admin could change a Super Admin's email and take over
    the account through "forgot password".
    """
    if acting_user.role == Role.SUPER_ADMIN:
        return True
    if acting_user.role == Role.HR_ADMIN:
        return target_user.role == Role.EMPLOYEE
    return False
