"""احراز هویت امن حساب مشترک مدیر با هش bcrypt و محافظت در برابر تلاش‌های ناموفق."""
from datetime import datetime, timedelta

import bcrypt
from sqlalchemy.orm import Session

from database.models import AuthAccount
from services.audit_service import add_audit_event

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 60


class AuthError(Exception):
    pass


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, password_hash: str) -> bool:
    if not plain or not password_hash:
        return False
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def authenticate(db: Session, username: str, password: str) -> AuthAccount:
    username = (username or "").strip()
    if not username:
        raise AuthError("نام کاربری را وارد کنید.")
    if not password:
        raise AuthError("رمز عبور را وارد کنید.")

    account = db.query(AuthAccount).filter(AuthAccount.username == username).first()
    now = datetime.now()

    if account and account.locked_until and account.locked_until > now:
        rem = max(1, int((account.locked_until - now).total_seconds()))
        raise AuthError(
            f"به دلیل تلاش‌های ناموفق متوالی، ورود تا {rem} ثانیه دیگر موقتاً مسدود است."
        )

    if not account or not verify_password(password, account.password_hash):
        if account:
            account.failed_attempts = (account.failed_attempts or 0) + 1
            if account.failed_attempts >= MAX_FAILED_ATTEMPTS:
                account.locked_until = now + timedelta(seconds=LOCKOUT_SECONDS)
                account.failed_attempts = 0
        add_audit_event(
            db,
            auth_account=username,
            action="LOGIN_FAIL",
            entity_type="AUTH",
            summary=f"تلاش ناموفق برای ورود با شناسه «{username}»",
        )
        db.commit()
        raise AuthError("نام کاربری یا رمز عبور اشتباه است.")

    if not account.is_active:
        raise AuthError("این حساب غیرفعال است.")

    if account.failed_attempts or account.locked_until:
        account.failed_attempts = 0
        account.locked_until = None
        db.commit()

    return account


def change_shared_password(
    db: Session,
    username: str,
    current_password: str,
    new_password: str,
    confirm_password: str,
) -> None:
    if not current_password:
        raise AuthError("رمز عبور فعلی را وارد کنید.")
    if not new_password or len(new_password.strip()) < 4:
        raise AuthError("رمز عبور جدید باید حداقل ۴ کاراکتر باشد.")
    if new_password != confirm_password:
        raise AuthError("رمز عبور جدید و تکرار آن یکسان نیستند.")
    if new_password == current_password:
        raise AuthError("رمز عبور جدید باید با رمز فعلی متفاوت باشد.")

    account = db.query(AuthAccount).filter(AuthAccount.username == username).first()
    if not account or not verify_password(current_password, account.password_hash):
        raise AuthError("رمز عبور فعلی اشتباه است.")

    account.password_hash = hash_password(new_password)
    account.password_changed_at = datetime.now()
    account.updated_at = datetime.now()
    add_audit_event(
        db,
        auth_account=account.username,
        action="PASSWORD_CHANGE",
        entity_type="AUTH",
        entity_id=account.id,
        summary=f"رمز عبور حساب مشترک «{account.username}» تغییر یافت.",
    )
    db.commit()
