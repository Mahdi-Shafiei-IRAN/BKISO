"""احراز هویت مدیر و کارشناسان با هش bcrypt و محافظت در برابر تلاش‌های ناموفق."""
from datetime import datetime, timedelta

import bcrypt
from sqlalchemy.orm import Session

from sqlalchemy.exc import IntegrityError
from database.models import AuthAccount, OperatorLogin, OperatorItem
from services.access import AccessDenied, bind_account, check_session, require_admin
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


def authenticate(db: Session, username: str, password: str) -> AuthAccount | OperatorLogin:
    db.info.pop("actor", None)
    username = (username or "").strip()
    if not username:
        raise AuthError("نام کاربری را وارد کنید.")
    if not password:
        raise AuthError("رمز عبور را وارد کنید.")

    model = AuthAccount if username == "admin" else OperatorLogin
    account = db.query(model).populate_existing().filter_by(username=username).first()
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
            auth_account=username[:50],
            action="LOGIN_FAIL",
            entity_type="AUTH",
            summary=f"تلاش ناموفق برای ورود با شناسه «{username}»",
        )
        db.commit()
        raise AuthError("نام کاربری یا رمز عبور اشتباه است.")

    enabled = (account.is_active if isinstance(account, AuthAccount) else
               db.query(OperatorItem.is_active).filter_by(id=account.operator_id).scalar())
    if not enabled:
        raise AuthError("این حساب غیرفعال است.")

    if account.failed_attempts or account.locked_until:
        account.failed_attempts = 0
        account.locked_until = None
        db.commit()

    bind_account(db, account)
    return account


def _validate_operator_password(password, confirmation):
    if password != confirmation:
        raise AuthError("رمز عبور و تکرار آن یکسان نیستند.")
    if not password or len(password.strip()) < 3 or len(password.encode("utf-8")) > 72:
        raise AuthError("رمز باید حداقل ۳ کاراکتر و حداکثر ۷۲ بایت باشد.")


def change_my_password(db, current_password, new_password, confirmation):
    _validate_operator_password(new_password, confirmation)
    if current_password == new_password:
        raise AuthError("رمز جدید باید با رمز فعلی متفاوت باشد.")
    try:
        actor = check_session(db)
        if actor.operator_id is None:
            raise AccessDenied("برای تغییر رمز مدیر از پنل مدیریت استفاده کنید.")
        login = (db.query(OperatorLogin).populate_existing().filter_by(
            operator_id=actor.operator_id, password_changed_at=actor.revision,
            username=actor.username).with_for_update().one_or_none())
        if login is None:
            raise AccessDenied("دسترسی حساب تغییر کرده است. دوباره وارد شوید.")
        if not verify_password(current_password, login.password_hash):
            raise AuthError("رمز عبور فعلی اشتباه است.")
        login.password_hash = hash_password(new_password)
        login.password_changed_at = datetime.now()
        login.failed_attempts = 0
        login.locked_until = None
        add_audit_event(db, actor.username, "PASSWORD_CHANGE", "AUTH",
                        "کارشناس رمز عبور خود را تغییر داد.", entity_id=actor.operator_id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    bind_account(db, login)


def set_operator_login(db, operator_id, username, password, confirmation):
    admin = require_admin(db)
    username = username.strip()
    if not username or len(username) > 50 or username.casefold() == "admin":
        raise AuthError("شناسه‌ای غیر از admin و حداکثر ۵۰ کاراکتر وارد کنید.")
    _validate_operator_password(password, confirmation)
    if not db.get(OperatorItem, operator_id):
        raise AuthError("کارشناس پیدا نشد.")
    if db.query(AuthAccount).filter_by(username=username).first():
        raise AuthError("نام کاربری قبلاً استفاده شده است.")
    hashed = hash_password(password)
    try:
        login = db.get(OperatorLogin, operator_id)
        if login is None:
            login = OperatorLogin(operator_id=operator_id)
            db.add(login)
        login.username = username
        login.password_hash = hashed
        login.password_changed_at = datetime.now()
        login.failed_attempts = 0
        login.locked_until = None
        add_audit_event(db, admin.username, "PASSWORD_CHANGE", "AUTH",
                        "تنظیم دسترسی ورود کارشناس", entity_id=operator_id)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AuthError("شناسه تکراری است یا کارشناس موجود نیست.") from exc
    except Exception:
        db.rollback()
        raise


def change_shared_password(
    db: Session,
    username: str,
    current_password: str,
    new_password: str,
    confirm_password: str,
) -> None:
    if db.info.get("actor") is not None:
        if require_admin(db).operator_id is not None:
            return change_my_password(db, current_password, new_password, confirm_password)
    if not current_password:
        raise AuthError("رمز عبور فعلی را وارد کنید.")
    if not new_password or len(new_password.strip()) < 8 or len(new_password.encode("utf-8")) > 72:
        raise AuthError("رمز باید حداقل ۸ کاراکتر و حداکثر ۷۲ بایت باشد.")
    if new_password != confirm_password:
        raise AuthError("رمز عبور جدید و تکرار آن یکسان نیستند.")
    if new_password == current_password:
        raise AuthError("رمز عبور جدید باید با رمز فعلی متفاوت باشد.")

    account = db.query(AuthAccount).populate_existing().filter(AuthAccount.username == username).first()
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
        summary=f"رمز عبور حساب مدیر «{account.username}» تغییر یافت.",
    )
    db.commit()
    bind_account(db, account)
