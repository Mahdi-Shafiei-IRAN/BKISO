"""Saved reports enter the queue automatically. Approval belongs to one source revision."""
import json
from services import periods
from datetime import datetime
from dataclasses import dataclass
from itertools import groupby

from sqlalchemy.orm import selectinload
from database.models import BackupSheet, ChecklistForm, ReviewState, OperatorItem
from services.access import require_admin, check_session
from services.audit_service import add_audit_event
from services.checklist_template import SHEETS, ANNUAL_IDS, weekly_items


@dataclass(frozen=True)
class Entry:
    key: str
    version: str
    number: int
    owner: str
    period: str
    title: str
    details: str
    signed: str


def version(sheet):
    return sheet.created_at.isoformat() + "/" + sheet.updated_at.isoformat()


def _marks(state, revision):
    return json.loads(state.approvals) if state and state.version == revision else {}


def backup_status(db, sheets):
    actor = check_session(db)
    sources = {"B:" + str(s.id): s for s in sheets
               if actor.scope is None or s.operator_id == actor.scope}
    approved = {}
    keys = list(sources)
    for start in range(0, len(keys), 500):
        batch = keys[start:start+500]
        current = dict(db.query(BackupSheet.id, BackupSheet.updated_at).filter(
            BackupSheet.id.in_([sources[k].id for k in batch])).all())
        for state in db.query(ReviewState).populate_existing().filter(ReviewState.key.in_(batch)):
            sheet = sources[state.key]
            if current.get(sheet.id) == sheet.updated_at and _marks(state, version(sheet)).get("1"):
                approved[sheet.id] = "تأیید شد"
    return approved


def queue(db):
    require_admin(db)
    states = {s.key: s for s in db.query(ReviewState).populate_existing()}
    result = []
    for s in db.query(BackupSheet).options(selectinload(BackupSheet.days)).populate_existing():
        key = f"B:{s.id}"
        ver = version(s)
        marks = _marks(states.get(key), ver)
        days = "، ".join(map(str, s.checked_day_numbers()))
        details = (f"کد سرویس: {s.service_code_snapshot or '—'}    نوع: {s.backup_type_snapshot}    "
                   f"بستر: {s.storage_type_snapshot}\nروزها: {days}\nیادداشت: {s.notes or '—'}")
        result.append(Entry(key, ver, 1, s.operator_title_snapshot, f"{s.jalali_year}/{s.jalali_month:02}",
                            "بکاپ " + s.service_title_snapshot, details, marks.get("1", "")))
    for form, owner in db.query(ChecklistForm, OperatorItem.title).outerjoin(
            OperatorItem, ChecklistForm.operator_id == OperatorItem.id).populate_existing():
        key = "C:" + form.key
        ver = str(form.revision)
        marks = _marks(states.get(key), ver)
        _, year, month = form.key.split("/")
        template = SHEETS[0 if int(month) else 1]
        data = json.loads(form.payload)
        code = int(month)
        period = periods.label(int(year), code)
        if code in periods.QUARTERS:
            for n, values in enumerate(data["rows"], 1):
                if any(values):
                    details = "\n".join(f"{h}: {v}" for h, v in zip(periods.HEADERS, values))
                    result.append(Entry(key, ver, n, owner or "admin", period,
                                        f"ریستور • {values[2]} • {values[0]} • {values[4]}",
                                        details, marks.get(str(n), "")))
            continue
        name = "پایش ماهانه" if 1 <= code <= 12 else template["name"]
        info = " | ".join(data["info"])
        items = weekly_items(code, data) if code else template["items"]
        for i, base in enumerate(items, 1):
            n = i if code else ANNUAL_IDS[i-1]
            values = data["rows"][n-1]
            if not any(v.strip() for v in values):
                continue
            details = info + "\n" + "\n".join(f"{h}: {v or '—'}" for h, v in
                      zip(template["headers"], tuple(base) + tuple(values)))
            result.append(Entry(key, ver, n, owner or "admin", period,
                                f"{name} • {i} • {base[2]}", details, marks.get(str(n), "")))
    return sorted(result, key=lambda e: e.period, reverse=True)


def approve(db, entries):
    try:
        actor = require_admin(db)
        check_session(db, lock=True)
        for key, group in groupby(sorted(entries, key=lambda e: e.key), key=lambda e: e.key):
            rows = list(group)
            backup = key.startswith("B:")
            src = db.get(BackupSheet if backup else ChecklistForm, int(key[2:]) if backup else key[2:],
                         populate_existing=True, with_for_update=True)
            if src is None:
                raise ValueError("گزارش حذف شده است.")
            ver = version(src) if backup else str(src.revision)
            valid = {1} if backup else {n for n, values in enumerate(json.loads(src.payload)["rows"], 1)
                                        if any(v.strip() for v in values)}
            if not backup and src.key.endswith("/00"):
                valid.intersection_update(ANNUAL_IDS)
            if any(r.version != ver or r.number not in valid for r in rows):
                raise ValueError("گزارش تغییر کرده است. پس از بازخوانی دوباره بررسی کنید.")
            state = db.get(ReviewState, key, populate_existing=True)
            marks = _marks(state, ver)
            new = [str(r.number) for r in rows if str(r.number) not in marks]
            if not new:
                continue
            if not state:
                state = ReviewState(key=key)
                db.add(state)
            marks.update(dict.fromkeys(new, actor.username + " • " + datetime.now().strftime("%Y-%m-%d %H:%M")))
            state.version = ver
            state.approvals = json.dumps(marks, ensure_ascii=False)
            add_audit_event(db, actor.username, "APPROVE", "REVIEW",
                            f"تأیید {key} نسخه {ver} ردیف‌های " + ", ".join(new))
        db.commit()
    except Exception:
        db.rollback()
        raise
