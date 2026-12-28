"""Server room checklists. Grants and form ownership are checked on each operation."""
import json
from services import periods
from utils import jalali

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from database.models import ChecklistGrant, ChecklistForm, OperatorItem, ReviewState
from services.access import AccessDenied, check_session, require_admin
from services.audit_service import add_audit_event
from services.checklist_template import SHEETS
from services.master_data_service import ValidationError


def allowed(db, *, lock=False):
    actor = check_session(db, lock=lock)
    if actor.scope is None:
        return True
    query = db.query(ChecklistGrant.operator_id).filter_by(operator_id=actor.scope)
    if lock:
        query = query.with_for_update(read=True)
    return query.first() is not None


def grants(db):
    require_admin(db)
    return {row[0] for row in db.query(ChecklistGrant.operator_id)}


def set_access(db, ids, enable):
    actor = require_admin(db)
    try:
        for owner in sorted(set(ids)):
            if not db.get(OperatorItem, owner):
                raise ValidationError("کارشناس پیدا نشد.")
            grant = db.get(ChecklistGrant, owner, populate_existing=True)
            if bool(grant) == enable:
                continue
            if enable:
                db.add(ChecklistGrant(operator_id=owner))
            else:
                db.delete(grant)
            action = "اعطای" if enable else "لغو"
            add_audit_event(db, actor.username, "UPDATE", "CHECKLIST",
                            f"{action} دسترسی چک‌لیست اتاق سرور برای کارشناس شماره {owner}", owner)
        db.commit()
    except Exception:
        db.rollback()
        raise


def _key(db, owner, year, month, *, lock=False):
    if not allowed(db, lock=lock):
        raise AccessDenied("دسترسی به چک‌لیست اتاق سرور ندارید.")
    actor = db.info["actor"]
    if actor.scope is not None and owner != actor.scope:
        raise AccessDenied("فقط فرم‌های خودتان در دسترس هستند.")
    if owner is not None and (type(owner) is not int or not db.get(OperatorItem, owner, populate_existing=True)):
        raise ValidationError("کارشناس معتبر نیست.")
    if type(year) is not int or type(month) is not int or not 1380 <= year <= 1460 or not periods.valid(year, month):
        raise ValidationError("دوره معتبر نیست.")
    return f"{owner if owner is not None else 'admin'}/{year}/{month:02}"


def history(db, owner):
    _key(db, owner, 1400, 0)
    return sorted([tuple(map(int, key.split("/")[1:])) for key, in
                   db.query(ChecklistForm.key).filter_by(operator_id=owner)], reverse=True)


def load(db, owner, year, month):
    key = _key(db, owner, year, month)
    form = db.get(ChecklistForm, key, populate_existing=True)
    if form is None:
        return 0, None
    return form.revision, json.loads(form.payload)


def review_numbers(db, owner, year, month, revision):
    key = _key(db, owner, year, month)
    state = db.get(ReviewState, "C:" + key, populate_existing=True)
    if state and state.version == str(revision):
        return tuple(map(int, json.loads(state.approvals)))
    return ()


def delete(db, owner, year, month, revision):
    try:
        key = _key(db, owner, year, month, lock=True)
        form = db.get(ChecklistForm, key, populate_existing=True, with_for_update=True)
        if not form or form.revision != revision:
            raise ValidationError("گزارش تغییر کرده یا حذف شده است. ابتدا بازخوانی کنید.")
        # Retain only the revision counter so an old open window cannot approve a replacement.
        db.merge(ReviewState(key="C:" + key, version=str(revision), approvals="{}"))
        db.delete(form)
        add_audit_event(db, db.info["actor"].username, "DELETE", "CHECKLIST",
                        f"حذف گزارش اتاق سرور {key} نسخه {revision}", owner)
        db.commit()
    except Exception:
        db.rollback()
        raise


def save(db, owner, year, month, revision, data):
    conflict = "این فرم در سیستم دیگری تغییر کرده است. قبل از ویرایش مجدد، فرم را بازخوانی کنید."
    try:
        key = _key(db, owner, year, month, lock=True)
        template = SHEETS[0 if month else 1]
        rows = data["rows"]
        restore = month in periods.QUARTERS
        if restore:
            dates = periods.dates(year, month)
            if (len(rows) != 15 or data["info"] or not any(any(r) for r in rows)
                    or not all(periods.valid_test(r, dates) for r in rows)):
                raise ValidationError("تاریخ، بانک، ابزار و نتیجه را برای هر آزمون کامل کنید.")
            template = {"name": periods.RESTORE}
        elif month >= 100 and (len(data["info"]) != 4 or
                data["info"][3] != jalali.fmt_ymd(year, *divmod(month, 100))):
            raise ValidationError("تاریخ پایش با پنجشنبهٔ انتخاب‌شده مطابقت ندارد.")
        elif len(rows) != len(template["items"]) or len(data["info"]) != 4:
            raise ValidationError("تعداد ردیف‌ها یا اطلاعات فرم صحیح نیست.")
        for row in (() if restore else rows):
            if not isinstance(row, list) or len(row) != 7 or not all(isinstance(v, str) for v in row):
                raise ValidationError("هر ردیف باید هفت خانهٔ متنی داشته باشد.")
        form = db.get(ChecklistForm, key, populate_existing=True, with_for_update=True)
        if (form.revision if form else 0) != revision:
            raise ValidationError(conflict)
        state = db.get(ReviewState, "C:" + key, populate_existing=True)
        payload = json.dumps(data, ensure_ascii=False)
        if form is None:
            new_revision = int(state.version) + 1 if state else 1
            db.execute(ChecklistForm.__table__.insert().values(
                key=key, operator_id=owner, revision=new_revision, payload=payload))
        else:
            before = json.loads(form.payload)
            form.payload = payload
            db.flush()
            new_revision = form.revision
            if state and state.version == str(revision):
                marks = json.loads(state.approvals)
                kept = {str(n): marks[str(n)] for n, row in enumerate(rows, 1)
                        if str(n) in marks and before["info"] == data["info"]
                        and before["rows"][n-1] == row and any(v.strip() for v in row)}
                state.version = str(new_revision)
                state.approvals = json.dumps(kept, ensure_ascii=False)
        add_audit_event(db, db.info["actor"].username, "UPDATE" if revision else "CREATE",
                        "CHECKLIST", f"ذخیره {template['name']} اتاق سرور {key}", owner)
        db.commit()
        return new_revision
    except (IntegrityError, StaleDataError) as exc:
        db.rollback()
        raise ValidationError(conflict) from exc
    except Exception:
        db.rollback()
        raise
