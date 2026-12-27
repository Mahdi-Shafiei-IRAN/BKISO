"""سرویس تولید مدل داده‌ای پاکسازی‌شده (Audit-Safe DTO) برای چاپ، PDF و Excel ممیزی."""
from dataclasses import dataclass
from datetime import datetime

from database.models import BackupSheet
from services.master_data_service import _IPV4_RE, _UNC_OR_DRIVE_RE
from utils import jalali


def _scrub(text: str | None) -> str:
    """لایه دفاع در عمق: اطمینان از عدم خروج هرگونه الگوی IP یا مسیر شبکه در خروجی ممیزی."""
    if not text:
        return ""
    cleaned = _UNC_OR_DRIVE_RE.sub("[REDACTED]", str(text))
    cleaned = _IPV4_RE.sub(" [REDACTED] ", cleaned)
    return cleaned.strip()


@dataclass(frozen=True)
class AuditMatrixRow:
    """یک سطر از ماتریس ۳۱ روزه استاندارد ممیزی ISO 27001 (عاری از هرگونه فیلد محرمانه)."""

    sheet_id: int
    jalali_year: int
    jalali_month: int
    month_name: str
    days_in_month: int
    service_code: str
    service_title: str
    operator_title: str
    backup_type: str
    storage_type: str
    checked_days: tuple[int, ...]
    total_days: int
    notes: str
    approval: str = "در انتظار"


@dataclass(frozen=True)
class AuditDayDetailRow:
    """یک ردیف تفصیلی به ازای هر روز بکاپ‌گیری برای شیت قابل فیلتر اکسل."""

    jalali_date: str
    jalali_year: int
    month_name: str
    jalali_day: int
    weekday_name: str
    service_code: str
    service_title: str
    backup_type: str
    storage_type: str
    operator_title: str


@dataclass(frozen=True)
class PeriodicAuditReport:
    """گزارش تجمیعی دوره‌ای / سالیانه آماده برای چاپ، PDF و Excel."""

    period_label: str
    filter_summary: str
    generated_at_jalali: str
    generated_by_account: str
    total_sheets: int
    total_backup_days: int
    unique_services_count: int
    matrix_rows: tuple[AuditMatrixRow, ...]
    day_rows: tuple[AuditDayDetailRow, ...]
    by_service: tuple[tuple[str, int], ...]
    by_backup_type: tuple[tuple[str, int], ...]
    by_storage_type: tuple[tuple[str, int], ...]
    by_operator: tuple[tuple[str, int], ...]
    by_month: tuple[tuple[str, int], ...]


def build_periodic_audit_report(
    sheets: list[BackupSheet],
    period_label: str,
    filter_summary: str = "همه موارد",
    generated_by_account: str = "admin",
    approvals=None,
) -> PeriodicAuditReport:
    """ساخت گزارش رسمی ممیزی منحصراً از فیلدهای Snapshot مجاز."""
    ordered = sorted(
        sheets,
        key=lambda s: (
            s.jalali_year,
            s.jalali_month,
            (s.service_title_snapshot or ""),
            (s.backup_type_snapshot or ""),
        ),
    )

    matrix_rows: list[AuditMatrixRow] = []
    for sh in ordered:
        jy, jm = int(sh.jalali_year), int(sh.jalali_month)
        dim = jalali.days_in_month(jy, jm)
        m_name = jalali.month_name(jm)
        s_code = _scrub(sh.service_code_snapshot) or "-"
        s_title = _scrub(sh.service_title_snapshot) or "-"
        op_title = _scrub(sh.operator_title_snapshot) or "-"
        b_type = _scrub(sh.backup_type_snapshot) or "-"
        st_type = _scrub(sh.storage_type_snapshot) or "-"
        notes = _scrub(sh.notes)
        days_tuple = tuple(sorted(d.jalali_day for d in sh.days if 1 <= d.jalali_day <= dim))
        cnt = len(days_tuple)


        matrix_rows.append(
            AuditMatrixRow(
                sheet_id=sh.id,
                jalali_year=jy,
                jalali_month=jm,
                month_name=m_name,
                days_in_month=dim,
                service_code=s_code,
                service_title=s_title,
                operator_title=op_title,
                approval=(approvals or {}).get(sh.id, "در انتظار"),
                backup_type=b_type,
                storage_type=st_type,
                checked_days=days_tuple,
                total_days=cnt,
                notes=notes,
            )
        )

    return summarize_rows(matrix_rows, period_label, filter_summary, generated_by_account)


def summarize_rows(matrix_rows, period_label, filter_summary, generated_by_account):
    day_rows: list[AuditDayDetailRow] = []

    by_service: dict[str, int] = {}
    by_type: dict[str, int] = {}
    by_storage: dict[str, int] = {}
    by_operator: dict[str, int] = {}
    by_month_map: dict[tuple[int, int], int] = {}
    service_keys = set()

    for row in matrix_rows:
        jy, jm, m_name = row.jalali_year, row.jalali_month, row.month_name
        s_code, s_title = row.service_code, row.service_title
        b_type, st_type, op_title = row.backup_type, row.storage_type, row.operator_title
        days_tuple, cnt = row.checked_days, row.total_days
        service_display = f"{s_code} — {s_title}" if s_code != "-" else s_title
        service_keys.add(service_display)
        by_service[service_display] = by_service.get(service_display, 0) + cnt
        by_type[b_type] = by_type.get(b_type, 0) + cnt
        by_storage[st_type] = by_storage.get(st_type, 0) + cnt
        by_operator[op_title] = by_operator.get(op_title, 0) + cnt
        by_month_map[(jy, jm)] = by_month_map.get((jy, jm), 0) + cnt

        for d_num in days_tuple:
            day_rows.append(
                AuditDayDetailRow(
                    jalali_date=jalali.fmt_ymd(jy, jm, d_num, sep="/"),
                    jalali_year=jy,
                    month_name=m_name,
                    jalali_day=d_num,
                    weekday_name=jalali.weekday_name(jy, jm, d_num, short=False),
                    service_code=s_code,
                    service_title=s_title,
                    backup_type=b_type,
                    storage_type=st_type,
                    operator_title=op_title,
                )
            )

    by_month_sorted = tuple(
        (f"{jalali.month_name(jm)} {jy}", val)
        for (jy, jm), val in sorted(by_month_map.items())
    )

    return PeriodicAuditReport(
        period_label=period_label,
        filter_summary=filter_summary,
        generated_at_jalali=jalali.fmt_datetime(datetime.now(), persian_digits=False),
        generated_by_account=(generated_by_account or "admin"),
        total_sheets=len(matrix_rows),
        total_backup_days=sum(r.total_days for r in matrix_rows),
        unique_services_count=len(service_keys),
        matrix_rows=tuple(matrix_rows),
        day_rows=tuple(day_rows),
        by_service=tuple(sorted(by_service.items(), key=lambda kv: kv[1], reverse=True)),
        by_backup_type=tuple(sorted(by_type.items(), key=lambda kv: kv[1], reverse=True)),
        by_storage_type=tuple(sorted(by_storage.items(), key=lambda kv: kv[1], reverse=True)),
        by_operator=tuple(sorted(by_operator.items(), key=lambda kv: kv[1], reverse=True)),
        by_month=by_month_sorted,
    )
