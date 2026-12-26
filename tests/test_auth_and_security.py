"""تست‌های احراز هویت bcrypt، قفل موقت، تغییر رمز و محافظت در برابر افشای اطلاعات محرمانه."""
import pytest

from database.models import AuditEvent, AuthAccount
from services import auth_service
from services.auth_service import AuthError
from services.master_data_service import ValidationError, save_item
from utils.logger import sanitize_error_text


def test_bcrypt_hashing_and_login_flow(db):
    acc = db.query(AuthAccount).filter_by(username="admin").first()
    assert acc is not None
    # رمز عبور هرگز به صورت متن ساده ذخیره نشده است
    assert acc.password_hash != "admin"
    assert acc.password_hash.startswith("$2")

    logged_in = auth_service.authenticate(db, "admin", "admin")
    assert logged_in.username == "admin"

    with pytest.raises(AuthError):
        auth_service.authenticate(db, "admin", "wrong-pass")

    fail_logs = db.query(AuditEvent).filter_by(action="LOGIN_FAIL").all()
    assert len(fail_logs) == 1


def test_lockout_after_repeated_failures_and_password_change(db):
    for _ in range(auth_service.MAX_FAILED_ATTEMPTS):
        with pytest.raises(AuthError):
            auth_service.authenticate(db, "admin", "bad")

    # اکنون حساب موقتاً قفل است حتی اگر رمز صحیح وارد شود
    with pytest.raises(AuthError, match="موقتاً مسدود"):
        auth_service.authenticate(db, "admin", "admin")

    # باز کردن قفل برای تست تغییر رمز
    acc = db.query(AuthAccount).filter_by(username="admin").first()
    acc.locked_until = None
    acc.failed_attempts = 0
    db.commit()

    auth_service.change_shared_password(db, "admin", "admin", "NewStrong#1405", "NewStrong#1405")
    with pytest.raises(AuthError):
        auth_service.authenticate(db, "admin", "admin")
    assert auth_service.authenticate(db, "admin", "NewStrong#1405").username == "admin"


def test_confidential_ip_and_unc_path_rejection(db):
    # تلاش برای وارد کردن IP یا مسیر شبکه در نام سرویس یا بستر ذخیره‌سازی باید متوقف شود
    for secret_input in (
        "192.168.10.25",
        "سرور 10.0.13.12",
        r"\\NAS01\Backups\SQL",
        r"D:\SecretBackups\DB",
    ):
        with pytest.raises(ValidationError, match="مجاز نیست"):
            save_item(db, "STORAGE_TYPE", title=secret_input)
        with pytest.raises(ValidationError, match="مجاز نیست"):
            save_item(db, "SERVICE", title="سرویس تست", description=secret_input)


def test_error_log_redacts_db_credentials():
    raw = "OperationalError: could not connect to postgresql+psycopg2://itapp:MySecret123@10.0.13.12:5432/itservicelog"
    clean = sanitize_error_text(raw)
    assert "MySecret123" not in clean
    assert "itapp:***@10.0.13.12" in clean
