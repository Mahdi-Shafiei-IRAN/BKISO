"""تب مدیریت مقادیر پایه (Master Data) + تاریخچه ممیزی و امنیت حساب مدیر."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.orm import Session

from database.connection import end_read_transaction
from database.models import OperatorLogin
from services.access import require_admin, principal, toggle_manager
from database.models import ManagerGrant
from services import checklist_service
from services import audit_service, auth_service, master_data_service as mds
from services.auth_service import AuthError
from services.master_data_service import ValidationError
from ui.theme import set_variant, theme, tone_color
from ui.widgets import (
    RtlTableWidget,
    StableComboBox,
    bind_debounced_search,
    configure_responsive_table,
    fast_populate_table,
)
from utils.logger import log


class MasterEntityEditor(QWidget):
    """ویرایشگر عمومی و یکپارچه برای هر یک از جداول مقادیر پایه."""

    changed = Signal()

    def __init__(
        self,
        db_session: Session,
        auth_username: str,
        kind: str,
        page_title: str,
        subtitle_hint: str,
        title_placeholder: str,
        code_placeholder: str = "",
        desc_placeholder: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.db = db_session
        self.auth_username = auth_username
        self.kind = kind
        self._cfg = mds.ENTITY_CONFIG[kind]
        self._page_title = page_title
        self._subtitle_hint = subtitle_hint
        self._title_ph = title_placeholder
        self._code_ph = code_placeholder
        self._desc_ph = desc_placeholder
        self.items = []
        self.usage_map: dict[int, int] = {}
        self.editing_id: int | None = None
        self._setup_ui()
        theme.changed.connect(self._recolor_rows)
        self.destroyed.connect(self._disconnect_theme)

    def _disconnect_theme(self, *_):
        try:
            theme.changed.disconnect(self._recolor_rows)
        except Exception:
            pass

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        lbl_title = QLabel(self._page_title)
        lbl_title.setObjectName("PageTitle")
        layout.addWidget(lbl_title)

        lbl_hint = QLabel(self._subtitle_hint)
        lbl_hint.setObjectName("Muted")
        lbl_hint.setWordWrap(True)
        layout.addWidget(lbl_hint)

        self.lbl_mode = QLabel(f"حالت: افزودن {self._cfg['fa_name']} جدید")
        self.lbl_mode.setObjectName("FieldLabel")
        layout.addWidget(self.lbl_mode)

        form_box = QGroupBox(f"فرم تعریف / ویرایش {self._cfg['fa_name']}")
        grid = QGridLayout(form_box)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        col_idx = 0
        self.txt_code = None
        if self._cfg["has_code"]:
            self.txt_code = QLineEdit()
            self.txt_code.setPlaceholderText(self._code_ph)
            grid.addWidget(QLabel("کد ممیزی (اختیاری):"), 0, col_idx)
            grid.addWidget(self.txt_code, 1, col_idx)
            grid.setColumnStretch(col_idx, 1)
            col_idx += 1

        self.txt_title = QLineEdit()
        self.txt_title.setPlaceholderText(self._title_ph)
        self.txt_title.returnPressed.connect(self.save_record)
        grid.addWidget(QLabel(f"عنوان {self._cfg['fa_name']} (الزامی):"), 0, col_idx)
        grid.addWidget(self.txt_title, 1, col_idx)
        grid.setColumnStretch(col_idx, 2)
        col_idx += 1

        self.txt_desc = None
        if self._cfg["has_desc"]:
            self.txt_desc = QLineEdit()
            self.txt_desc.setPlaceholderText(self._desc_ph)
            self.txt_desc.returnPressed.connect(self.save_record)
            grid.addWidget(QLabel("توضیح کلی (اختیاری):"), 0, col_idx)
            grid.addWidget(self.txt_desc, 1, col_idx)
            grid.setColumnStretch(col_idx, 2)
            col_idx += 1

        self.chk_active = QCheckBox("فعال (قابل انتخاب در فرم گزارش)")
        self.chk_active.setChecked(True)
        grid.addWidget(self.chk_active, 1, col_idx)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.btn_up = QPushButton("▲ بالا")
        set_variant(self.btn_up, "ghost")
        self.btn_up.setCursor(Qt.PointingHandCursor)
        self.btn_up.clicked.connect(lambda: self._move(-1))

        self.btn_down = QPushButton("▼ پایین")
        set_variant(self.btn_down, "ghost")
        self.btn_down.setCursor(Qt.PointingHandCursor)
        self.btn_down.clicked.connect(lambda: self._move(1))

        self.btn_toggle_active = QPushButton("تغییر وضعیت فعال/غیرفعال")
        set_variant(self.btn_toggle_active, "ghost")
        self.btn_toggle_active.setCursor(Qt.PointingHandCursor)
        self.btn_toggle_active.clicked.connect(self.toggle_selected_active)

        self.btn_new = QPushButton("جدید / پاک کردن فرم")
        set_variant(self.btn_new, "ghost")
        self.btn_new.setCursor(Qt.PointingHandCursor)
        self.btn_new.clicked.connect(self.clear_form)

        self.btn_delete = QPushButton("حذف")
        set_variant(self.btn_delete, "danger")
        self.btn_delete.setCursor(Qt.PointingHandCursor)
        self.btn_delete.clicked.connect(self.delete_selected)

        self.btn_save = QPushButton("ثبت / ذخیره")
        set_variant(self.btn_save, "success")
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.clicked.connect(self.save_record)

        btn_row.addWidget(self.btn_up)
        btn_row.addWidget(self.btn_down)
        btn_row.addWidget(self.btn_toggle_active)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_new)
        btn_row.addWidget(self.btn_delete)
        btn_row.addWidget(self.btn_save)
        grid.addLayout(btn_row, 2, 0, 1, col_idx + 1)

        layout.addWidget(form_box)

        # جدول فهرست مقادیر پایه
        headers = ["ترتیب"]
        if self._cfg["has_code"]:
            headers.append("کد سرویس")
        headers.append(f"عنوان {self._cfg['fa_name']}")
        if self._cfg["has_desc"]:
            headers.append("توضیحات")
        headers.extend(["وضعیت", "تعداد برگه‌های وابسته"])

        self.table = RtlTableWidget()
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        selection_bar = QHBoxLayout()
        selection_bar.addWidget(self.table.selection_control())
        selection_bar.addStretch()
        if self.kind == "OPERATOR":
            self.btn_login = QPushButton("حساب و رمز عبور")
            self.btn_login.setEnabled(False)
            self.btn_login.clicked.connect(self._edit_login)
            selection_bar.addWidget(self.btn_login)
            if principal(self.db).operator_id is None:
                role = QPushButton("اعطا / لغو مدیریت")
                role.clicked.connect(self._role)
                selection_bar.addWidget(role)
            self.btn_grant = QPushButton("اعطای اتاق سرور")
            self.btn_revoke = QPushButton("لغو اتاق سرور")
            self.btn_grant.clicked.connect(lambda: self._set_checklist_access(True))
            self.btn_revoke.clicked.connect(lambda: self._set_checklist_access(False))
            set_variant(self.btn_revoke, "danger")
            selection_bar.addWidget(self.btn_grant)
            selection_bar.addWidget(self.btn_revoke)
        layout.addLayout(selection_bar)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        configure_responsive_table(self.table)

        hdr = self.table.horizontalHeader()
        for i in range(len(headers)):
            if headers[i].startswith("عنوان") or headers[i] == "توضیحات":
                hdr.setSectionResizeMode(i, QHeaderView.Stretch)
            else:
                hdr.setSectionResizeMode(i, QHeaderView.ResizeToContents)

        self.table.itemSelectionChanged.connect(self._on_row_selected)
        layout.addWidget(self.table, 1)

    def _role(self):
        rows = self.table.selectionModel().selectedRows()
        if len(rows) != 1:
            QMessageBox.information(self, "مدیریت", "فقط یک کارشناس را انتخاب کنید.")
            return
        item = self.items[rows[0].row()]
        active = item.id in self.managers
        verb = "لغو" if active else "فعال"
        if QMessageBox.question(self, "مدیریت", f"دسترسی کامل مدیریت و تأیید گزارش برای {item.title} {verb} شود؟",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            toggle_manager(self.db, item.id, active)
        except (ValueError, PermissionError) as exc:
            QMessageBox.warning(self, "مدیریت", str(exc))
        self.load_data()

    def _set_checklist_access(self, enable):
        ids = [self.items[i.row()].id for i in self.table.selectionModel().selectedRows()]
        if not ids:
            QMessageBox.information(self, "دسترسی", "یک یا چند کارشناس را تیک بزنید.")
            return
        verb = "فعال" if enable else "لغو"
        if QMessageBox.question(self, "چک‌لیست اتاق سرور",
                                f"دسترسی {len(ids)} کارشناس انتخاب‌شده {verb} شود؟",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            checklist_service.set_access(self.db, ids, enable)
            self.load_data()
        except Exception:
            self.db.rollback()
            log.exception("Checklist grant failed")
            QMessageBox.warning(self, "خطا", "وضعیت دسترسی را دوباره بررسی کنید.")

    def _edit_login(self):
        require_admin(self.db)
        item = self._selected_item()
        if not item:
            return
        owner = item.id
        current = self.db.query(OperatorLogin.username).filter_by(operator_id=owner).scalar()
        end_read_transaction(self.db)
        dialog = QDialog(self)
        dialog.setWindowTitle(f"دسترسی ورود — {item.title}")
        dialog.setMinimumWidth(420)
        form = QFormLayout(dialog)
        note = QLabel("این حساب به تمام برگه‌های قبلی و جدید همین کارشناس دسترسی دارد."
                      " برای جلوگیری از ورود دیگران با حساب مدیر، رمز مشترک قبلی را تغییر دهید.")
        note.setWordWrap(True)
        form.addRow(note)
        username = QLineEdit(current or f"op{owner}")
        username.setMaxLength(50)
        password, confirmation = QLineEdit(), QLineEdit()
        for field in (password, confirmation):
            field.setEchoMode(QLineEdit.Password)
        password.setPlaceholderText("حداقل ۳ کاراکتر")
        form.addRow("نام کاربری", username)
        form.addRow("رمز جدید", password)
        form.addRow("تکرار رمز", confirmation)
        if not item.is_active:
            form.addRow(QLabel("ورود تا زمان فعال‌سازی کارشناس مسدود است."))
        save = QPushButton("ذخیره دسترسی")
        cancel = QPushButton("انصراف")
        form.addRow(cancel, save)
        cancel.clicked.connect(dialog.reject)

        def submit():
            try:
                auth_service.set_operator_login(self.db, owner, username.text(),
                                                password.text(), confirmation.text())
            except AuthError as exc:
                QMessageBox.warning(dialog, "خطا", str(exc))
                return
            except Exception:
                self.db.rollback()
                QMessageBox.warning(dialog, "خطا", "ذخیره دسترسی ممکن نشد.")
                return
            dialog.accept()

        save.clicked.connect(submit)
        if dialog.exec():
            self.load_data()
            QMessageBox.information(self, "ذخیره شد", "دسترسی ورود کارشناس ذخیره شد.")
        password.clear()
        confirmation.clear()
        dialog.deleteLater()

    def load_data(self):
        if len(self.table.selectionModel().selectedRows()) > 1:
            self.clear_form()
        selected_id = self.editing_id
        self.items = mds.list_items(self.db, self.kind, active_only=False)
        self.usage_map = mds.usage_counts_map(self.db, self.kind)
        if self.kind == "OPERATOR":
            self.btn_login.setEnabled(selected_id is not None)
            logins = dict(self.db.query(OperatorLogin.operator_id, OperatorLogin.username).all())
            self.managers = {r[0] for r in self.db.query(ManagerGrant.operator_id)}
            grants = checklist_service.grants(self.db) | self.managers
        end_read_transaction(self.db)

        def _fill():
            self.table.setRowCount(len(self.items))
            for row, item in enumerate(self.items):
                col = 0
                c_order = QTableWidgetItem(str(row + 1))
                c_order.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, col, c_order)
                col += 1

                if self._cfg["has_code"]:
                    c_code = QTableWidgetItem(item.service_code or "—")
                    c_code.setTextAlignment(Qt.AlignCenter)
                    self.table.setItem(row, col, c_code)
                    col += 1

                title = item.title
                if self.kind == "OPERATOR":
                    title += "   |   " + logins.get(item.id, "بدون حساب ورود")
                    if item.id in self.managers:
                        title += " (مدیر)"
                    title += "   |   اتاق سرور: " + ("مجاز" if item.id in grants else "بدون دسترسی")
                title_cell = QTableWidgetItem(title)
                title_cell.setToolTip(title)
                self.table.setItem(row, col, title_cell)
                col += 1

                if self._cfg["has_desc"]:
                    self.table.setItem(row, col, QTableWidgetItem(item.description or "—"))
                    col += 1

                status_txt = "فعال" if item.is_active else "غیرفعال"
                c_status = QTableWidgetItem(status_txt)
                c_status.setTextAlignment(Qt.AlignCenter)
                c_status.setForeground(
                    QColor(tone_color("success" if item.is_active else "muted"))
                )
                self.table.setItem(row, col, c_status)
                col += 1

                used = self.usage_map.get(item.id, 0)
                c_used = QTableWidgetItem(str(used))
                c_used.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, col, c_used)

        fast_populate_table(self.table, _fill)
        if selected_id is not None:
            idx = next((i for i, it in enumerate(self.items) if it.id == selected_id), -1)
            if idx >= 0:
                self.table.blockSignals(True)
                self.table.selectRow(idx)
                self.table.blockSignals(False)

    def _recolor_rows(self, *_):
        status_col = self.table.columnCount() - 2
        for row, item in enumerate(self.items):
            if row < self.table.rowCount():
                cell = self.table.item(row, status_col)
                if cell is not None:
                    cell.setForeground(
                        QColor(tone_color("success" if item.is_active else "muted"))
                    )

    def _selected_item(self):
        sel = self.table.selectionModel().selectedRows()
        row = sel[0].row() if len(sel) == 1 else -1
        if 0 <= row < len(self.items):
            return self.items[row]
        return None

    def _enable_single_edit(self, enabled):
        for widget in (self.btn_save, self.btn_up, self.btn_down, self.txt_title,
                       self.txt_code, self.txt_desc, self.chk_active):
            if widget is not None:
                widget.setEnabled(enabled)

    def _on_row_selected(self):
        count = len(self.table.selectionModel().selectedRows())
        if self.kind == "OPERATOR":
            self.btn_login.setEnabled(count == 1)
        self._enable_single_edit(count <= 1)
        if count > 1:
            self.editing_id = None
            self.lbl_mode.setText(f"{count} مورد برای حذف یا تغییر وضعیت انتخاب شده است")
            return
        if not count:
            self.clear_form()
            return
        item = self._selected_item()
        if not item:
            return
        self.editing_id = item.id
        self.txt_title.setText(item.title)
        if self.txt_code is not None:
            self.txt_code.setText(item.service_code or "")
        if self.txt_desc is not None:
            self.txt_desc.setText(item.description or "")
        self.chk_active.setChecked(bool(item.is_active))
        self.lbl_mode.setText(f"حالت: در حال ویرایش «{item.title}»")

    def clear_form(self):
        if self.kind == "OPERATOR":
            self.btn_login.setEnabled(False)
        self._enable_single_edit(True)
        self.editing_id = None
        self.txt_title.clear()
        if self.txt_code is not None:
            self.txt_code.clear()
        if self.txt_desc is not None:
            self.txt_desc.clear()
        self.chk_active.setChecked(True)
        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        self.table.blockSignals(False)
        self.lbl_mode.setText(f"حالت: افزودن {self._cfg['fa_name']} جدید")

    def save_record(self):
        self.btn_save.setEnabled(False)
        try:
            mds.save_item(
                self.db,
                kind=self.kind,
                title=self.txt_title.text(),
                auth_account=self.auth_username,
                item_id=self.editing_id,
                code=self.txt_code.text() if self.txt_code is not None else None,
                description=self.txt_desc.text() if self.txt_desc is not None else None,
                is_active=self.chk_active.isChecked(),
            )
            was_edit = self.editing_id is not None
            self.clear_form()
            self.load_data()
            self.changed.emit()
            QMessageBox.information(
                self,
                "موفق",
                f"اطلاعات {self._cfg['fa_name']} با موفقیت {'به‌روزرسانی' if was_edit else 'ثبت'} شد.",
            )
        except ValidationError as exc:
            QMessageBox.warning(self, "اعتبارسنجی", str(exc))
        except Exception as exc:
            log.exception("Failed to save master item (%s)", self.kind)
            QMessageBox.critical(self, "خطا", f"ذخیره اطلاعات ممکن نشد:\n{exc}")
        finally:
            self.btn_save.setEnabled(True)

    def _handle_batch(self, deleting):
        items = [self.items[i.row()] for i in self.table.selectionModel().selectedRows()]
        if len(items) < 2:
            return False
        if deleting:
            changes = {it.id: False if self.usage_map.get(it.id) else None for it in items}
            removed = sum(value is None for value in changes.values())
            question = (f"{removed} مورد بدون سابقه حذف و "
                        f"{len(items) - removed} مورد دارای سابقه غیرفعال شود؟")
        else:
            changes = {it.id: not it.is_active for it in items}
            question = f"{sum(changes.values())} مورد فعال و {len(items) - sum(changes.values())} مورد غیرفعال شود؟"
        if QMessageBox.question(self, "تأیید تغییر گروهی", question,
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            try:
                mds.apply_batch(self.db, self.kind, changes, self.auth_username)
            except ValidationError as exc:
                QMessageBox.warning(self, "خطا", str(exc))
                return True
            except Exception:
                log.exception("Master data batch failed")
                QMessageBox.warning(self, "خطا", "تغییر گروهی انجام نشد.")
                return True
            self.clear_form()
            self.load_data()
            self.changed.emit()
        return True

    def toggle_selected_active(self):
        if self._handle_batch(False):
            return
        item = self._selected_item()
        if not item:
            QMessageBox.information(self, "توجه", "ابتدا یک ردیف را از جدول انتخاب کنید.")
            return
        try:
            new_state = not bool(item.is_active)
            mds.set_item_active(
                self.db, self.kind, item.id, new_state, auth_account=self.auth_username
            )
            self.editing_id = item.id
            self.chk_active.setChecked(new_state)
            self.load_data()
            self.changed.emit()
        except ValidationError as exc:
            QMessageBox.warning(self, "خطا", str(exc))

    def delete_selected(self):
        if self._handle_batch(True):
            return
        item = self._selected_item()
        if not item:
            QMessageBox.information(self, "توجه", "ابتدا یک ردیف را از جدول انتخاب کنید.")
            return

        used = self.usage_map.get(item.id, 0)
        if used > 0:
            ans = QMessageBox.question(
                self,
                "دارای سابقه گزارش",
                f"«{item.title}» در {used} برگه گزارش ثبت‌شده استفاده شده است و برای حفظ سوابق "
                "تاریخی قابل حذف کامل نیست.\n\n"
                "آیا مایلید به جای حذف، آن را «غیرفعال» کنید تا در گزارش‌های جدید نمایش داده نشود؟",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if ans == QMessageBox.Yes and item.is_active:
                mds.set_item_active(
                    self.db, self.kind, item.id, False, auth_account=self.auth_username
                )
                self.clear_form()
                self.load_data()
                self.changed.emit()
                QMessageBox.information(self, "انجام شد", f"«{item.title}» غیرفعال شد.")
            return

        confirm = QMessageBox.question(
            self,
            "تأیید حذف",
            f"آیا از حذف کامل «{item.title}» مطمئن هستید؟",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        try:
            mds.delete_item(self.db, self.kind, item.id, auth_account=self.auth_username)
            self.clear_form()
            self.load_data()
            self.changed.emit()
            QMessageBox.information(self, "موفق", f"«{item.title}» حذف شد.")
        except ValidationError as exc:
            QMessageBox.warning(self, "خطا", str(exc))

    def _move(self, delta: int):
        item = self._selected_item()
        if not item:
            QMessageBox.information(self, "توجه", "ابتدا یک مورد را از جدول انتخاب کنید.")
            return
        self.editing_id = item.id
        mds.move_item(self.db, self.kind, item.id, delta)
        self.load_data()
        self.changed.emit()


class AuditAndSecuritySubPage(QWidget):
    """زیرتب مشاهده تاریخچه عملیات سیستمی (Audit Trail) و تغییر رمز حساب مدیر."""

    def __init__(self, db_session: Session, auth_username: str, parent=None):
        super().__init__(parent)
        self.db = db_session
        self.auth_username = auth_username
        self._events = []
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        title = QLabel("امنیت حساب مدیر و تاریخچه عملیات سیستمی")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        # کارت تغییر رمز حساب مدیر
        pwd_box = QGroupBox(f"تغییر رمز عبور حساب مدیر ({self.auth_username})")
        pwd_layout = QHBoxLayout(pwd_box)
        pwd_layout.setSpacing(8)

        self.txt_cur_pwd = QLineEdit()
        self.txt_cur_pwd.setEchoMode(QLineEdit.Password)
        self.txt_cur_pwd.setPlaceholderText("رمز عبور فعلی...")

        self.txt_new_pwd = QLineEdit()
        self.txt_new_pwd.setEchoMode(QLineEdit.Password)
        self.txt_new_pwd.setPlaceholderText("رمز عبور جدید (حداقل ۸ کاراکتر)...")

        self.txt_confirm_pwd = QLineEdit()
        self.txt_confirm_pwd.setEchoMode(QLineEdit.Password)
        self.txt_confirm_pwd.setPlaceholderText("تکرار رمز عبور جدید...")
        self.txt_confirm_pwd.returnPressed.connect(self._change_password)

        btn_pwd = QPushButton("تغییر رمز عبور")
        btn_pwd.setCursor(Qt.PointingHandCursor)
        btn_pwd.clicked.connect(self._change_password)

        pwd_layout.addWidget(self.txt_cur_pwd, 1)
        pwd_layout.addWidget(self.txt_new_pwd, 1)
        pwd_layout.addWidget(self.txt_confirm_pwd, 1)
        pwd_layout.addWidget(btn_pwd)
        layout.addWidget(pwd_box)

        # فیلتر و جدول تاریخچه ممیزی
        bar = QHBoxLayout()
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("جست‌وجو در تاریخچه عملیات...")
        self.txt_search.setClearButtonEnabled(True)
        bind_debounced_search(self.txt_search, self.load_data)

        self.cmb_entity = StableComboBox()
        for label, key in [
            ("همه بخش‌ها", None),
            ("برگه‌های گزارش بکاپ", "BACKUP_SHEET"),
            ("سرویس‌های بکاپ", "SERVICE"),
            ("کارشناسان", "OPERATOR"),
            ("چک‌لیست اتاق سرور", "CHECKLIST"),
            ("انواع بکاپ", "BACKUP_TYPE"),
            ("انواع بستر ذخیره‌سازی", "STORAGE_TYPE"),
            ("احراز هویت و امنیت", "AUTH"),
        ]:
            self.cmb_entity.addItem(label, key)
        self.cmb_entity.currentIndexChanged.connect(self.load_data)

        btn_refresh = QPushButton("بروزرسانی تاریخچه")
        set_variant(btn_refresh, "ghost")
        btn_refresh.setCursor(Qt.PointingHandCursor)
        btn_refresh.clicked.connect(self.load_data)

        bar.addWidget(QLabel("جست‌وجو:"))
        bar.addWidget(self.txt_search, 2)
        bar.addWidget(QLabel("بخش:"))
        bar.addWidget(self.cmb_entity, 1)
        bar.addWidget(btn_refresh)
        btn_delete = QPushButton("حذف انتخاب‌ها")
        set_variant(btn_delete, "danger")
        btn_delete.clicked.connect(self._delete_events)
        bar.addWidget(btn_delete)
        layout.addLayout(bar)

        self.table = RtlTableWidget()
        self.table.setColumnCount(5)
        controls = QHBoxLayout()
        controls.addWidget(self.table.selection_control())
        controls.addStretch()
        controls.addWidget(QLabel("نگهداری تاریخچه مشترک: ۷ روز"))
        layout.addLayout(controls)
        self.table.setHorizontalHeaderLabels(
            ["زمان (شمسی)", "نام کاربری", "نوع عملیات", "بخش", "شرح عملیات"]
        )
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        configure_responsive_table(self.table)
        hdr = self.table.horizontalHeader()
        for c in range(4):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.Stretch)
        layout.addWidget(self.table, 1)

    def _delete_events(self):
        ids = [self._events[i.row()].id for i in self.table.selectionModel().selectedRows()]
        if not ids:
            QMessageBox.information(self, "تاریخچه", "ابتدا ردیف‌های مورد نظر را انتخاب کنید.")
            return
        if QMessageBox.question(self, "حذف از تاریخچه مشترک",
                                f"{len(ids)} رویداد برای همه کاربران حذف شود؟",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            audit_service.purge_events(self.db, ids)
            self.db.commit()
        except Exception:
            self.db.rollback()
            log.exception("Audit deletion failed")
            QMessageBox.warning(self, "خطا", "حذف تاریخچه انجام نشد.")
            return
        self.load_data()

    def _change_password(self):
        try:
            auth_service.change_shared_password(
                self.db,
                username=self.auth_username,
                current_password=self.txt_cur_pwd.text(),
                new_password=self.txt_new_pwd.text(),
                confirm_password=self.txt_confirm_pwd.text(),
            )
            self.txt_cur_pwd.clear()
            self.txt_new_pwd.clear()
            self.txt_confirm_pwd.clear()
            self.load_data()
            QMessageBox.information(self, "موفق", "رمز عبور حساب مدیر با موفقیت تغییر یافت.")
        except AuthError as exc:
            QMessageBox.warning(self, "خطا", str(exc))

    def load_data(self):
        self._events = audit_service.list_audit_events(
            self.db,
            limit=300,
            entity_type=self.cmb_entity.currentData(),
            search=self.txt_search.text(),
        )
        end_read_transaction(self.db)

        action_labels = {
            "CREATE": "ایجاد",
            "UPDATE": "ویرایش",
            "DELETE": "حذف",
            "ACTIVATE": "فعال‌سازی",
            "DEACTIVATE": "غیرفعال‌سازی",
            "PASSWORD_CHANGE": "تغییر رمز",
            "LOGIN_FAIL": "ورود ناموفق",
        }
        entity_labels = {
            "BACKUP_SHEET": "گزارش بکاپ",
            "SERVICE": "سرویس بکاپ",
            "OPERATOR": "کارشناس",
            "CHECKLIST": "چک‌لیست اتاق سرور",
            "BACKUP_TYPE": "نوع بکاپ",
            "STORAGE_TYPE": "بستر ذخیره‌سازی",
            "AUTH": "امنیت حساب",
        }

        def _fill():
            self.table.setRowCount(len(self._events))
            for r, ev in enumerate(self._events):
                c_dt = QTableWidgetItem(ev.jalali_datetime)
                c_dt.setTextAlignment(Qt.AlignCenter)
                c_acc = QTableWidgetItem(ev.auth_account)
                c_acc.setTextAlignment(Qt.AlignCenter)
                c_act = QTableWidgetItem(action_labels.get(ev.action, ev.action))
                c_act.setTextAlignment(Qt.AlignCenter)
                c_ent = QTableWidgetItem(entity_labels.get(ev.entity_type, ev.entity_type))
                c_ent.setTextAlignment(Qt.AlignCenter)
                c_sum = QTableWidgetItem(ev.summary)
                self.table.setItem(r, 0, c_dt)
                self.table.setItem(r, 1, c_acc)
                self.table.setItem(r, 2, c_act)
                self.table.setItem(r, 3, c_ent)
                self.table.setItem(r, 4, c_sum)

        fast_populate_table(self.table, _fill)


class MasterDataPage(QWidget):
    """تب اول برنامه: پنل جامع مدیریت مقادیر پایه و تنظیمات امنیتی."""

    data_changed = Signal()

    def __init__(self, db_session: Session, auth_username: str, parent=None):
        super().__init__(parent)
        require_admin(db_session)
        self.db = db_session
        self.auth_username = auth_username
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(0)

        self.inner_tabs = QTabWidget()

        self.page_services = MasterEntityEditor(
            self.db,
            self.auth_username,
            kind="SERVICE",
            page_title="مدیریت سرویس‌ها و سامانه‌های بکاپ",
            subtitle_hint=(
                "فهرست سرویس‌هایی که گزارش بکاپ سالیانه/ماهانه برای آن‌ها ثبت می‌شود. "
                "صرفاً عنوان مجاز ممیزی و کد دارایی (Asset ID) را وارد کنید و از ثبت IP یا نام محرمانه خودداری نمایید."
            ),
            title_placeholder="مثلاً: سرویس پایگاه‌داده مالی",
            code_placeholder="مثلاً: SRV-DB-01",
            desc_placeholder="توضیح کلی سرویس (اختیاری)...",
        )

        self.page_operators = MasterEntityEditor(
            self.db,
            self.auth_username,
            kind="OPERATOR",
            page_title="مدیریت کارشناسان و حساب‌های ورود",
            subtitle_hint=(
                "ابتدا رمز مدیر را در «تاریخچه تغییرات و رمز عبور» خصوصی کنید. "
                "برای تعریف یا تغییر رمز، یک کارشناس را تیک بزنید. غیرفعال‌سازی کارشناس ورود او را می‌بندد."
            ),
            title_placeholder="مثلاً: کارشناس ۴",
        )

        self.page_backup_types = MasterEntityEditor(
            self.db,
            self.auth_username,
            kind="BACKUP_TYPE",
            page_title="مدیریت انواع بکاپ",
            subtitle_hint="تعریف و ویرایش انواع عملیات پشتیبان‌گیری (مانند Full، Incremental، Differential و ...).",
            title_placeholder="مثلاً: Full یا Snapshot",
            desc_placeholder="توضیح مختصر نوع بکاپ (اختیاری)...",
        )

        self.page_storage_types = MasterEntityEditor(
            self.db,
            self.auth_username,
            kind="STORAGE_TYPE",
            page_title="مدیریت نوع بسترهای ذخیره‌سازی",
            subtitle_hint=(
                "صرفاً نوع کلی محل نگهداری بکاپ (مانند سرور بکاپ، NAS، هارد اکسترنال، Tape) را بدون درج مسیر شبکه یا IP وارد کنید."
            ),
            title_placeholder="مثلاً: NAS یا Tape",
            desc_placeholder="توضیح کلی رسانه ذخیره‌سازی (اختیاری)...",
        )

        self.page_audit = AuditAndSecuritySubPage(self.db, self.auth_username)

        for editor in (
            self.page_services,
            self.page_operators,
            self.page_backup_types,
            self.page_storage_types,
        ):
            editor.changed.connect(self.data_changed.emit)

        self.inner_tabs.addTab(self.page_services, "سرویس‌های بکاپ")
        self.inner_tabs.addTab(self.page_operators, "کارشناسان و دسترسی ورود")
        self.inner_tabs.addTab(self.page_backup_types, "انواع بکاپ")
        self.inner_tabs.addTab(self.page_storage_types, "نوع بستر ذخیره‌سازی")
        self.inner_tabs.addTab(self.page_audit, "تاریخچه تغییرات و رمز عبور")

        self.inner_tabs.currentChanged.connect(self._on_subtab_changed)
        layout.addWidget(self.inner_tabs)

    def _on_subtab_changed(self, idx: int):
        w = self.inner_tabs.widget(idx)
        if w is not None and hasattr(w, "load_data"):
            w.load_data()

    def load_data(self):
        w = self.inner_tabs.currentWidget()
        if w is not None and hasattr(w, "load_data"):
            w.load_data()
