"""اجرای غیرهمزمان عملیات شبکه و دیسک در QThread بدون قفل شدن رابط کاربری."""
from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot
from PySide6.QtWidgets import QApplication, QMessageBox

try:
    import shiboken6

    def _is_valid(obj) -> bool:
        return obj is not None and shiboken6.isValid(obj)
except ImportError:
    def _is_valid(obj) -> bool:
        return obj is not None


_ACTIVE_WORKERS = set()


def wait_for_active_workers(timeout_ms: int = 3000):
    for worker in list(_ACTIVE_WORKERS):
        try:
            if _is_valid(worker.thread) and worker.thread.isRunning():
                worker.thread.wait(timeout_ms)
        except Exception:
            pass
        _ACTIVE_WORKERS.discard(worker)


class _RunnerThread(QThread):
    def __init__(self, function):
        super().__init__()
        self._function = function
        self.ok = False
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = self._function()
            self.ok = True
        except Exception as exc:
            self.error = str(exc)
            self.ok = False


class FunctionWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, function, parent=None):
        app = QApplication.instance()
        super().__init__(parent)
        if app is not None and self.thread() is not app.thread():
            self.moveToThread(app.thread())
        self.function = function
        self.thread = _RunnerThread(function)
        self.thread.finished.connect(self._on_thread_finished, Qt.QueuedConnection)

    def start(self):
        _ACTIVE_WORKERS.add(self)
        self.thread.start()

    @Slot()
    def _on_thread_finished(self):
        _ACTIVE_WORKERS.discard(self)
        ok = self.thread.ok
        result = self.thread.result
        error = self.thread.error
        self.thread.result = None
        self.thread.deleteLater()
        self.deleteLater()
        if ok:
            self.finished.emit(result)
        else:
            self.failed.emit(error)


def run_export_task(
    parent_widget,
    export_fn,
    success_message: str,
    error_prefix: str = "خطا در تولید فایل خروجی",
):
    if not _is_valid(parent_widget) or not parent_widget.isVisible():
        try:
            export_fn()
            QMessageBox.information(parent_widget, "موفق", success_message)
        except Exception as exc:
            QMessageBox.critical(parent_widget, "خطا", f"{error_prefix}:\n{exc}")
        return

    QApplication.setOverrideCursor(Qt.WaitCursor)
    worker = FunctionWorker(export_fn)

    def _ok(_):
        while QApplication.overrideCursor() is not None:
            QApplication.restoreOverrideCursor()
        if _is_valid(parent_widget):
            QMessageBox.information(parent_widget, "موفق", success_message)

    def _fail(msg):
        while QApplication.overrideCursor() is not None:
            QApplication.restoreOverrideCursor()
        if _is_valid(parent_widget):
            QMessageBox.critical(parent_widget, "خطا", f"{error_prefix}:\n{msg}")

    worker.finished.connect(_ok)
    worker.failed.connect(_fail)
    worker.start()
