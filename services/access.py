"""Authenticated session scope, independent of form fields and audit labels."""
from dataclasses import dataclass
from datetime import datetime

from database.models import AuthAccount, OperatorItem, OperatorLogin


class AccessDenied(PermissionError):
    pass


@dataclass(frozen=True)
class Principal:
    username: str
    operator_id: int | None
    revision: datetime | None


def bind_account(db, account):
    if isinstance(account, AuthAccount) and account.username == "admin" and account.is_active:
        owner = None
    elif isinstance(account, OperatorLogin) and account.operator_id is not None:
        owner = account.operator_id
    else:
        raise AccessDenied("حساب نامعتبر است.")
    actor = Principal(account.username, owner, account.password_changed_at)
    db.info["actor"] = actor
    return actor


def principal(db):
    actor = db.info.get("actor")
    if not isinstance(actor, Principal):
        raise AccessDenied("ابتدا وارد حساب کاربری شوید.")
    return actor


def require_admin(db):
    actor = principal(db)
    if actor.operator_id is not None:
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
    if query.first() is None:
        raise AccessDenied("دسترسی این حساب تغییر کرده است. دوباره وارد شوید.")
    return actor
