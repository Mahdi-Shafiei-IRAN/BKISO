"""پیکربندی مشترک تست‌های خودکار روی دیتابیس SQLite موقت در حالت بدون پنجره (offscreen)."""
import os
import tempfile

_TMP_DIR = tempfile.mkdtemp(prefix="bkiso-tests-")
os.environ["BKISO_DB"] = "sqlite:///" + os.path.join(_TMP_DIR, "test.sqlite").replace("\\", "/")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from database.connection import SessionLocal, _seed_defaults, engine  # noqa: E402
from database.models import Base  # noqa: E402


@pytest.fixture
def db():
    assert engine.dialect.name == "sqlite"
    db_file = os.path.abspath(engine.url.database)
    assert db_file.startswith(os.path.abspath(_TMP_DIR))
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        _seed_defaults(session)
        from services.access import bind_account
        from database.models import AuthAccount
        bind_account(session, session.query(AuthAccount).filter_by(username="admin").one())
        yield session
    finally:
        session.close()


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from ui.theme import theme

    app = QApplication.instance() or QApplication([])
    app.setLayoutDirection(Qt.RightToLeft)
    theme.apply()
    return app


@pytest.fixture
def dialogs(monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    calls = []
    answers = {"question": QMessageBox.Yes}

    def recorder(kind):
        def fake(*args, **_kwargs):
            calls.append((kind, args[2] if len(args) > 2 else ""))
            return answers["question"] if kind == "question" else QMessageBox.Ok

        return fake

    for kind in ("information", "warning", "critical", "question"):
        monkeypatch.setattr(QMessageBox, kind, recorder(kind))
    return calls, answers
