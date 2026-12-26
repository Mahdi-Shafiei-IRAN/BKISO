"""ثبت و پاک‌سازی تاریخچه عملیات."""
from datetime import datetime, timedelta
import json

from sqlalchemy.orm import Session

from database.models import AuditEvent
from services.access import require_admin
from utils import jalali


def purge_events(db, ids):
    require_admin(db)
    return db.query(AuditEvent).filter(AuditEvent.id.in_(ids)).delete(synchronize_session=False)


def purge_expired():
    from database.connection import SessionLocal

    cutoff = datetime.now() - timedelta(days=7)
    with SessionLocal.begin() as db:
        return db.query(AuditEvent).filter(AuditEvent.occurred_at < cutoff).delete(
            synchronize_session=False
        )


def add_audit_event(
    db: Session,
    auth_account: str,
    action: str,
    entity_type: str,
    summary: str,
    entity_id: int | None = None,
    details: dict | None = None,
) -> AuditEvent:
    """افزودن رکورد ممیزی به تراکنش جاری (بدون commit مستقل تا اتمیک بماند)."""
    now = datetime.now()
    details_txt = None
    if details is not None:
        details_txt = json.dumps(details, ensure_ascii=False, default=str)
    ev = AuditEvent(
        occurred_at=now,
        jalali_datetime=jalali.fmt_datetime(now, persian_digits=False),
        auth_account=(auth_account or "admin").strip() or "admin",
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary[:500],
        details_json=details_txt,
    )
    db.add(ev)
    return ev


def list_audit_events(
    db: Session,
    limit: int = 250,
    entity_type: str | None = None,
    search: str = "",
) -> list[AuditEvent]:
    require_admin(db)
    q = db.query(AuditEvent)
    if entity_type:
        q = q.filter(AuditEvent.entity_type == entity_type)
    words = [w.strip() for w in (search or "").split() if w.strip()]
    for w in words:
        like = f"%{w}%"
        q = q.filter(
            (AuditEvent.summary.ilike(like))
            | (AuditEvent.jalali_datetime.ilike(like))
            | (AuditEvent.action.ilike(like))
            | (AuditEvent.auth_account.ilike(like))
        )
    return q.order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc()).limit(limit).all()
