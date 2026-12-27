"""Authenticated session scope, independent of form fields and audit labels."""
from dataclasses import dataclass
from datetime import datetime

from database.models import AuthAccount, OperatorItem, OperatorLogin, ManagerGrant


class AccessDenied(PermissionError):
    pass


@dataclass(frozen=True)
class Principal:
    username: str
    operator_id: int | None
    revision: datetime | None
    manager: bool = False

    @property
    def is_admin(self):
        return self.operator_id is None or self.manager

    @property
    def scope(self):
        return None if self.is_admin else self.operator_id


def has_role(db, owner):
    return owner is not None and db.query(ManagerGrant.operator_id).filter_by(operator_id=owner).first() is not None


def toggle_manager(db, owner, expected):
    from services.audit_service import add_audit_event
    try:
        actor = check_session(db, lock=True)
        if actor.operator_id is not None:
            raise AccessDenied("تنها ادمین اصلی می‌تواند نقش مدیر را تغییر دهد.")
        login = db.query(OperatorLogin).filter_by(operator_id=owner).with_for_update().one_or_none()
        if not login:
            raise ValueError("ابتدا حساب ورود ایجاد کنید.")
        grant = db.get(ManagerGrant, owner, populate_existing=True)
        if bool(grant) != expected:
            raise ValueError("نقش قبلاً تغییر کرده است. فهرست را بازخوانی کنید.")
        if grant:
            db.delete(grant)
        else:
            db.add(ManagerGrant(operator_id=owner))
        title = "لغو مدیریت" if expected else "اعطای مدیریت"
        add_audit_event(db, actor.username, "UPDATE", "AUTH", f"{title} برای {login.username}", owner)
        db.commit()
    except Exception:
        db.rollback()
        raise


def bind_account(db, account):
    if isinstance(account, AuthAccount) and account.username == "admin" and account.is_active:
        owner = None
    elif isinstance(account, OperatorLogin) and account.operator_id is not None:
        owner = account.operator_id
    else:
        raise AccessDenied("حساب نامعتبر است.")
    actor = Principal(account.username, owner, account.password_changed_at, has_role(db, owner))
    db.info["actor"] = actor
    return actor


def principal(db):
    actor = db.info.get("actor")
    if not isinstance(actor, Principal):
        raise AccessDenied("ابتدا وارد حساب کاربری شوید.")
    return actor


def require_admin(db):
    actor = principal(db)
    if not actor.is_admin:
        raise AccessDenied("فقط مدیر به این قسمت دسترسی دارد.")
    return check_session(db)


def check_session(db, lock=False):
    actor = principal(db)
    if actor.operator_id is None:
        query = db.query(AuthAccount.username).filter_by(
            username=actor.username, is_active=True, password_changed_at=actor.revision)
    else:
        query = db.query(OperatorLogin.username).join(OperatorItem).filter(
            OperatorLogin.operator_id == actor.operator_id,
            OperatorLogin.username == actor.username,
            OperatorLogin.password_changed_at == actor.revision,
            OperatorItem.is_active.is_(True))
    if lock:
        query = query.with_for_update(read=True)
    if query.first() is None or actor.manager != has_role(db, actor.operator_id):
        raise AccessDenied("دسترسی این حساب تغییر کرده است. دوباره وارد شوید.")
    return actor
