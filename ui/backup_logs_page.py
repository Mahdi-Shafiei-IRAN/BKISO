"""تب اصلی فعالیت روزانه/سالیانه: فرم تقویم تیک‌خور ماهانه + فیلتر، سوابق و خروجی ممیزی."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.orm import Session

from database.connection import end_read_transaction
from services import backup_sheet_service as bss
from services import master_data_service as mds
from services import report_service
from services.master_data_service import ValidationError
from ui.async_worker import run_export_task
from ui.bulk_year_dialog import BulkYearPatternDialog
from ui.month_day_grid import JalaliMonthDayGrid
from ui.sheet_detail_dialog import SheetDetailDialog
from ui.theme import set_tone, set_variant
from ui.widgets import (
    RtlTableWidget,
    bind_debounced_search,
    configure_responsive_table,
    fast_populate_table,
    prevent_vertical_crush,
)
from utils import jalali
from utils.logger import log

PAGE_SIZE = 50


class BackupLogsPage(QWidget):
    """فرم انتخاب سرویس/کارشناس/نوع بکاپ/سال/ماه با تقویم تیک‌خور + جدول سوابق و گزارش ممیزی."""

    def __init__(self, db_session: Session, auth_username: str, parent=None):
        super().__init__(parent)
        self.db = db_session
        self.auth_username = auth_username
        self._syncing_form = False
        self._current_page = 1
        self._total_pages = 1
        self._page_items = []
        self._all_filtered = []
        self._setup_ui()
        self.reload_master_combos()
        self.sync_calendar_with_selection()
        self.refresh_table()

    def _setup_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setObjectName("Transparent")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.viewport().setObjectName("Transparent")

        content = QWidget()
        content.setObjectName("Transparent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(10)

        # ==================== بخش ۱: فرم ثبت / ویرایش برگه ماهانه ====================
        entry_box = QGroupBox("ثبت و ویرایش گزارش پشتیبان‌گیری (انتخاب ماهانه / سالیانه)")
        e_layout = QVBoxLayout(entry_box)
        e_layout.setSpacing(8)

        # ردیف اول فرم: سرویس بکاپ، کارشناس، نوع بکاپ، نوع بستر
        row1 = QGridLayout()
        row1.setHorizontalSpacing(10)
        row1.setVerticalSpacing(4)

        self.cmb_service = QComboBox()
        self.cmb_operator = QComboBox()
        self.cmb_backup_type = QComboBox()
        self.cmb_storage_type = QComboBox()

        row1.addWidget(QLabel("۱. نام سرویس بکاپ:"), 0, 0)
        row1.addWidget(self.cmb_service, 1, 0)
        row1.setColumnStretch(0, 3)

        row1.addWidget(QLabel("۲. کارشناس انجام‌دهنده:"), 0, 1)
        row1.addWidget(self.cmb_operator, 1, 1)
        row1.setColumnStretch(1, 2)

        row1.addWidget(QLabel("۳. نوع بکاپ:"), 0, 2)
        row1.addWidget(self.cmb_backup_type, 1, 2)
        row1.setColumnStretch(2, 2)

        row1.addWidget(QLabel("۴. نوع بستر ذخیره‌سازی:"), 0, 3)
        row1.addWidget(self.cmb_storage_type, 1, 3)
        row1.setColumnStretch(3, 2)

        e_layout.addLayout(row1)

        # ردیف دوم فرم: سال، ماه، جابه‌جایی سریع ماه، توضیح کوتاه و وضعیت برگه
        row2 = QHBoxLayout()
        row2.setSpacing(8)

        self.cmb_year = QComboBox()
        cur_y, cur_m = jalali.current_jalali_ym()
        for y in range(cur_y + 2, cur_y - 7, -1):
            self.cmb_year.addItem(jalali.to_persian_digits(y), y)
        idx_y = self.cmb_year.findData(cur_y)
        if idx_y >= 0:
            self.cmb_year.setCurrentIndex(idx_y)

        self.cmb_month = QComboBox()
        for m in range(1, 13):
            self.cmb_month.addItem(f"{jalali.to_persian_digits(m)} — {jalali.month_name(m)}", m)
        self.cmb_month.setCurrentIndex(cur_m - 1)

        btn_prev_m = QPushButton("▶ ماه قبل")
        set_variant(btn_prev_m, "ghost")
        btn_prev_m.setCursor(Qt.PointingHandCursor)
        btn_prev_m.clicked.connect(lambda: self._step_month(-1))

        btn_next_m = QPushButton("ماه بعد ◀")
        set_variant(btn_next_m, "ghost")
        btn_next_m.setCursor(Qt.PointingHandCursor)
        btn_next_m.clicked.connect(lambda: self._step_month(1))

        self.txt_notes = QLineEdit()
        self.txt_notes.setPlaceholderText("توضیح مختصر ماه (اختیاری — بدون IP یا اطلاعات محرمانه)...")

        self.lbl_sheet_state = QLabel("برگه جدید")
        self.lbl_sheet_state.setObjectName("Chip")
        set_tone(self.lbl_sheet_state, "muted")

        row2.addWidget(QLabel("۵. سال:"))
        row2.addWidget(self.cmb_year)
        row2.addWidget(QLabel("۶. ماه:"))
        row2.addWidget(self.cmb_month)
        row2.addWidget(btn_prev_m)
        row2.addWidget(btn_next_m)
        row2.addWidget(self.txt_notes, 1)
        row2.addWidget(self.lbl_sheet_state)
        e_layout.addLayout(row2)

        # شبکه تیک‌خور روزهای ماه
        self.month_grid = JalaliMonthDayGrid()
        e_layout.addWidget(self.month_grid)

        # ردیف دکمه‌های ثبت فرم
        save_bar = QHBoxLayout()
        save_bar.setSpacing(8)

        self.btn_bulk_year = QPushButton("ثبت الگوی سریع برای چند ماه سال...")
        set_variant(self.btn_bulk_year, "ghost")
        self.btn_bulk_year.setCursor(Qt.PointingHandCursor)
        self.btn_bulk_year.clicked.connect(self._open_bulk_year_dialog)

        save_bar.addWidget(self.btn_bulk_year)
        save_bar.addStretch()

        self.btn_save = QPushButton("ثبت / ذخیره برگه این ماه")
        set_variant(self.btn_save, "success")
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.clicked.connect(lambda: self.save_current_sheet(advance_next=False))

        self.btn_save_next = QPushButton("ذخیره و رفتن به ماه بعد ◀")
        self.btn_save_next.setCursor(Qt.PointingHandCursor)
        self.btn_save_next.clicked.connect(lambda: self.save_current_sheet(advance_next=True))

        save_bar.addWidget(self.btn_save)
        save_bar.addWidget(self.btn_save_next)
        e_layout.addLayout(save_bar)

        layout.addWidget(entry_box)

        # اتصال تغییرات کمبوباکس‌های کلیدی به بارگذاری خودکار تیک‌های قبلی آن ماه
        for cmb in (
            self.cmb_service,
            self.cmb_backup_type,
            self.cmb_storage_type,
            self.cmb_year,
            self.cmb_month,
        ):
            cmb.currentIndexChanged.connect(self._on_identity_combo_changed)

        # ==================== بخش ۲: نوار خلاصه آماری (KPI) ====================
        kpi_strip = QHBoxLayout()
        kpi_strip.setSpacing(10)
        self.kpi_labels: dict[str, QLabel] = {}
        for key, caption, tone in [
            ("sheets", "تعداد برگه‌های ماهانه (در فیلتر)", "primary"),
            ("days", "مجموع کل نوبت‌های بکاپ (روزها)", "success"),
            ("services", "سرویس‌های دارای گزارش", "warning"),
        ]:
            card = QFrame()
            card.setObjectName("Card")
            c_lay = QHBoxLayout(card)
            c_lay.setContentsMargins(14, 8, 14, 8)
            cap = QLabel(caption)
            cap.setObjectName("Muted")
            val = QLabel("۰")
            val.setObjectName("StatValue")
            set_tone(val, tone)
            c_lay.addWidget(cap)
            c_lay.addStretch()
            c_lay.addWidget(val)
            prevent_vertical_crush(card)
            self.kpi_labels[key] = val
            kpi_strip.addWidget(card, 1)
        layout.addLayout(kpi_strip)

        # ==================== بخش ۳: فیلترها، جدول سوابق و چاپ/خروجی ====================
        hist_box = QGroupBox("سوابق برگه‌های ثبت‌شده، فیلتر و خروجی ممیزی ISO 27001")
        h_layout = QVBoxLayout(hist_box)
        h_layout.setSpacing(8)

        # نوار فیلتر ردیف اول
        f_row1 = QHBoxLayout()
        f_row1.setSpacing(6)

        self.f_year = QComboBox()
        self.f_month_from = QComboBox()
        self.f_month_to = QComboBox()
        for m in range(1, 13):
            lbl = f"{jalali.to_persian_digits(m)} - {jalali.month_name(m)}"
            self.f_month_from.addItem(lbl, m)
            self.f_month_to.addItem(lbl, m)
        self.f_month_from.setCurrentIndex(0)
        self.f_month_to.setCurrentIndex(11)

        self.f_service = QComboBox()
        self.f_operator = QComboBox()
        self.f_backup_type = QComboBox()
        self.f_storage_type = QComboBox()

        f_row1.addWidget(QLabel("سال:"))
        f_row1.addWidget(self.f_year)
        f_row1.addWidget(QLabel("از ماه:"))
        f_row1.addWidget(self.f_month_from)
        f_row1.addWidget(QLabel("تا ماه:"))
        f_row1.addWidget(self.f_month_to)
        f_row1.addWidget(QLabel("سرویس:"))
        f_row1.addWidget(self.f_service, 1)
        f_row1.addWidget(QLabel("کارشناس:"))
        f_row1.addWidget(self.f_operator)
        f_row1.addWidget(QLabel("نوع بکاپ:"))
        f_row1.addWidget(self.f_backup_type)
        f_row1.addWidget(QLabel("بستر:"))
        f_row1.addWidget(self.f_storage_type)
        h_layout.addLayout(f_row1)

        # نوار فیلتر ردیف دوم + دکمه‌های عملیات و گزارش
        f_row2 = QHBoxLayout()
        f_row2.setSpacing(6)

        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("جست‌وجو در نام سرویس، کد، کارشناس، نوع بکاپ، ماه یا توضیحات...")
        self.txt_search.setClearButtonEnabled(True)
        bind_debounced_search(self.txt_search, self._reset_page_and_refresh)

        self.cmb_sort = QComboBox()
        for label, key in [
            ("جدیدترین سال و ماه", "ym_desc"),
            ("قدیمی‌ترین سال و ماه (فروردین ← اسفند)", "ym_asc"),
            ("نام سرویس بکاپ", "service"),
            ("بیشترین روز بکاپ", "days_desc"),
        ]:
            self.cmb_sort.addItem(label, key)

        btn_reset_filters = QPushButton("پاک کردن فیلترها")
        set_variant(btn_reset_filters, "ghost")
        btn_reset_filters.setCursor(Qt.PointingHandCursor)
        btn_reset_filters.clicked.connect(self.reset_filters)

        btn_edit_sel = QPushButton("ویرایش در تقویم بالا")
        set_variant(btn_edit_sel, "ghost")
        btn_edit_sel.setCursor(Qt.PointingHandCursor)
        btn_edit_sel.clicked.connect(self.load_selected_into_form)

        btn_detail = QPushButton("جزئیات")
        set_variant(btn_detail, "ghost")
        btn_detail.setCursor(Qt.PointingHandCursor)
        btn_detail.clicked.connect(self.show_selected_details)

        btn_del = QPushButton("حذف")
        set_variant(btn_del, "danger")
        btn_del.setCursor(Qt.PointingHandCursor)
        btn_del.clicked.connect(self.delete_selected_sheet)

        btn_preview = QPushButton("گزارش تجمیعی و چاپ")
        btn_preview.setCursor(Qt.PointingHandCursor)
        btn_preview.clicked.connect(self.open_periodic_report_dialog)

        btn_pdf = QPushButton("خروجی PDF")
        btn_pdf.setCursor(Qt.PointingHandCursor)
        btn_pdf.clicked.connect(self.export_pdf_direct)

        btn_excel = QPushButton("خروجی Excel")
        set_variant(btn_excel, "success")
        btn_excel.setCursor(Qt.PointingHandCursor)
        btn_excel.clicked.connect(self.export_excel_direct)

        f_row2.addWidget(QLabel("جست‌وجو:"))
        f_row2.addWidget(self.txt_search, 2)
        f_row2.addWidget(QLabel("چیدمان:"))
        f_row2.addWidget(self.cmb_sort)
        f_row2.addWidget(btn_reset_filters)
        f_row2.addWidget(btn_detail)
        f_row2.addWidget(btn_edit_sel)
        f_row2.addWidget(btn_del)
        f_row2.addWidget(btn_preview)
        f_row2.addWidget(btn_pdf)
        f_row2.addWidget(btn_excel)
        h_layout.addLayout(f_row2)

        for f_cmb in (
            self.f_year,
            self.f_month_from,
            self.f_month_to,
            self.f_service,
            self.f_operator,
            self.f_backup_type,
            self.f_storage_type,
            self.cmb_sort,
        ):
            f_cmb.currentIndexChanged.connect(self._reset_page_and_refresh)

        # جدول سوابق
        self.table = RtlTableWidget()
        self.table.setColumnCount(8)
        self.table.setHorizontalHeaderLabels(
            [
                "ردیف",
                "سال و ماه",
                "سرویس بکاپ",
                "نوع بکاپ",
                "نوع بستر",
                "کارشناس",
                "تعداد روز",
                "روزهای بکاپ‌گیری در ماه",
            ]
        )
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setMinimumHeight(230)
        configure_responsive_table(self.table)
        self.table.doubleClicked.connect(lambda *_: self.show_selected_details())

        hdr = self.table.horizontalHeader()
        for col in (0, 1, 3, 4, 5, 6):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(7, QHeaderView.Stretch)
        h_layout.addWidget(self.table, 1)

        # نوار صفحه‌بندی پایین جدول
        page_bar = QHBoxLayout()
        self.lbl_page_info = QLabel("")
        self.lbl_page_info.setObjectName("Muted")

        self.btn_prev_page = QPushButton("صفحه قبل")
        set_variant(self.btn_prev_page, "ghost")
        self.btn_prev_page.clicked.connect(lambda: self._go_page(self._current_page - 1))

        self.btn_next_page = QPushButton("صفحه بعد")
        set_variant(self.btn_next_page, "ghost")
        self.btn_next_page.clicked.connect(lambda: self._go_page(self._current_page + 1))

        page_bar.addWidget(self.lbl_page_info)
        page_bar.addStretch()
        page_bar.addWidget(self.btn_prev_page)
        page_bar.addWidget(self.btn_next_page)
        h_layout.addLayout(page_bar)

        layout.addWidget(hist_box, 1)

        scroll.setWidget(content)
        outer.addWidget(scroll)

    # ------------------------------------------------------------------ بارگذاری مقادیر پایه
    def _populate_combo(self, cmb: QComboBox, items, label_fn, all_placeholder: str | None = None):
        prev = cmb.currentData()
        cmb.blockSignals(True)
        cmb.clear()
        if all_placeholder is not None:
            cmb.addItem(all_placeholder, None)
        for it in items:
            cmb.addItem(label_fn(it), it.id)
        if prev is not None:
            idx = cmb.findData(prev)
            if idx >= 0:
                cmb.setCurrentIndex(idx)
        cmb.blockSignals(False)

    def reload_master_combos(self):
        self._syncing_form = True
        try:
            active_services = mds.list_items(self.db, "SERVICE", active_only=True)
            all_services = mds.list_items(self.db, "SERVICE", active_only=False)

            active_ops = mds.list_items(self.db, "OPERATOR", active_only=True)
            all_ops = mds.list_items(self.db, "OPERATOR", active_only=False)

            active_types = mds.list_items(self.db, "BACKUP_TYPE", active_only=True)
            all_types = mds.list_items(self.db, "BACKUP_TYPE", active_only=False)

            active_storages = mds.list_items(self.db, "STORAGE_TYPE", active_only=True)
            all_storages = mds.list_items(self.db, "STORAGE_TYPE", active_only=False)

            self._populate_combo(self.cmb_service, active_services, lambda s: s.display_label())
            if not active_services:
                self.cmb_service.addItem("— ابتدا در پنل مدیریت یک سرویس بکاپ تعریف کنید —", None)

            self._populate_combo(self.cmb_operator, active_ops, lambda o: o.title)
            self._populate_combo(self.cmb_backup_type, active_types, lambda t: t.title)
            self._populate_combo(self.cmb_storage_type, active_storages, lambda st: st.title)

            def _fmt_filter_item(it, base_label):
                return base_label if it.is_active else f"{base_label} (غیرفعال)"

            self._populate_combo(
                self.f_service,
                all_services,
                lambda s: _fmt_filter_item(s, s.display_label()),
                "همه سرویس‌ها",
            )
            self._populate_combo(
                self.f_operator,
                all_ops,
                lambda o: _fmt_filter_item(o, o.title),
                "همه کارشناسان",
            )
            self._populate_combo(
                self.f_backup_type,
                all_types,
                lambda t: _fmt_filter_item(t, t.title),
                "همه انواع",
            )
            self._populate_combo(
                self.f_storage_type,
                all_storages,
                lambda st: _fmt_filter_item(st, st.title),
                "همه بسترها",
            )

            # سال‌های موجود در فیلتر و فرم
            years = bss.available_years(self.db)
            prev_fy = self.f_year.currentData()
            self.f_year.blockSignals(True)
            self.f_year.clear()
            self.f_year.addItem("همه سال‌ها", None)
            for y in years:
                self.f_year.addItem(jalali.to_persian_digits(y), y)
            if prev_fy is not None:
                idx = self.f_year.findData(prev_fy)
                if idx >= 0:
                    self.f_year.setCurrentIndex(idx)
            self.f_year.blockSignals(False)

            prev_cy = self.cmb_year.currentData() or jalali.current_jalali_year()
            self.cmb_year.blockSignals(True)
            self.cmb_year.clear()
            for y in years:
                self.cmb_year.addItem(jalali.to_persian_digits(y), y)
            idx_cy = self.cmb_year.findData(prev_cy)
            if idx_cy >= 0:
                self.cmb_year.setCurrentIndex(idx_cy)
            self.cmb_year.blockSignals(False)

            end_read_transaction(self.db)
        finally:
            self._syncing_form = False

    def load_data(self):
        self.reload_master_combos()
        self.sync_calendar_with_selection()
        self.refresh_table()

    # ------------------------------------------------------------------ هماهنگی تقویم با انتخاب بالا
    def _on_identity_combo_changed(self, *_):
        if self._syncing_form:
            return
        self.sync_calendar_with_selection()

    def sync_calendar_with_selection(self):
        jy = self.cmb_year.currentData() or jalali.current_jalali_year()
        jm = self.cmb_month.currentData() or 1
        sid = self.cmb_service.currentData()
        btid = self.cmb_backup_type.currentData()
        stid = self.cmb_storage_type.currentData()

        existing = None
        if sid and btid and stid:
            existing = bss.find_sheet(self.db, sid, btid, stid, jy, jm)
        others = bss.other_backups_in_month(
            self.db,
            sid,
            jy,
            jm,
            exclude_sheet_id=existing.id if existing else None,
        )
        end_read_transaction(self.db)

        if existing is not None:
            idx_op = self.cmb_operator.findData(existing.operator_id)
            if idx_op >= 0:
                self.cmb_operator.blockSignals(True)
                self.cmb_operator.setCurrentIndex(idx_op)
                self.cmb_operator.blockSignals(False)
            self.txt_notes.setText(existing.notes or "")
            days = existing.checked_day_numbers()
            self.month_grid.set_year_month(jy, jm, checked_days=days, other_hints=others)
            self.lbl_sheet_state.setText(
                f"ویرایش برگه موجود ({jalali.to_persian_digits(len(days))} روز ثبت‌شده)"
            )
            set_tone(self.lbl_sheet_state, "success")
        else:
            self.txt_notes.clear()
            self.month_grid.set_year_month(jy, jm, checked_days=[], other_hints=others)
            self.lbl_sheet_state.setText("برگه جدید — روزها را تیک بزنید")
            set_tone(self.lbl_sheet_state, "muted")

    def _step_month(self, delta: int):
        jy = int(self.cmb_year.currentData() or jalali.current_jalali_year())
        jm = int(self.cmb_month.currentData() or 1) + delta
        if jm > 12:
            jm = 1
            jy += 1
        elif jm < 1:
            jm = 12
            jy -= 1

        self._syncing_form = True
        try:
            idx_y = self.cmb_year.findData(jy)
            if idx_y < 0:
                self.cmb_year.addItem(jalali.to_persian_digits(jy), jy)
                idx_y = self.cmb_year.findData(jy)
            self.cmb_year.setCurrentIndex(idx_y)
            self.cmb_month.setCurrentIndex(jm - 1)
        finally:
            self._syncing_form = False
        self.sync_calendar_with_selection()

    # ------------------------------------------------------------------ ذخیره برگه ماهانه
    def save_current_sheet(self, advance_next: bool = False):
        self.btn_save.setEnabled(False)
        self.btn_save_next.setEnabled(False)
        try:
            sid = self.cmb_service.currentData()
            oid = self.cmb_operator.currentData()
            btid = self.cmb_backup_type.currentData()
            stid = self.cmb_storage_type.currentData()
            jy = self.cmb_year.currentData()
            jm = self.cmb_month.currentData()
            days = self.month_grid.checked_days()

            sheet, created = bss.save_monthly_sheet(
                self.db,
                service_id=sid,
                operator_id=oid,
                backup_type_id=btid,
                storage_type_id=stid,
                jalali_year=jy,
                jalali_month=jm,
                checked_days=days,
                auth_account=self.auth_username,
                notes=self.txt_notes.text(),
            )
            self.refresh_table()
            ym_fa = jalali.month_label(jy, jm)
            if advance_next:
                self._step_month(1)
            else:
                self.sync_calendar_with_selection()
                QMessageBox.information(
                    self,
                    "ثبت موفق",
                    f"برگه بکاپ «{sheet.service_title_snapshot}» برای «{ym_fa}» "
                    f"با {jalali.to_persian_digits(len(days))} روز تیک‌خورده "
                    f"{'ایجاد' if created else 'به‌روزرسانی'} شد.",
                )
        except ValidationError as exc:
            QMessageBox.warning(self, "اعتبارسنجی فرم", str(exc))
        except Exception as exc:
            log.exception("Failed saving monthly sheet")
            QMessageBox.critical(self, "خطا", f"ثبت برگه با خطا مواجه شد:\n{exc}")
        finally:
            self.btn_save.setEnabled(True)
            self.btn_save_next.setEnabled(True)

    def _open_bulk_year_dialog(self):
        sid = self.cmb_service.currentData()
        oid = self.cmb_operator.currentData()
        btid = self.cmb_backup_type.currentData()
        stid = self.cmb_storage_type.currentData()
        jy = self.cmb_year.currentData()
        if not all((sid, oid, btid, stid, jy)):
            QMessageBox.warning(
                self,
                "توجه",
                "ابتدا سرویس بکاپ، کارشناس، نوع بکاپ، نوع بستر و سال مورد نظر را انتخاب کنید.",
            )
            return
        dlg = BulkYearPatternDialog(
            self.db,
            auth_username=self.auth_username,
            service_id=sid,
            service_label=self.cmb_service.currentText(),
            operator_id=oid,
            operator_label=self.cmb_operator.currentText(),
            backup_type_id=btid,
            backup_type_label=self.cmb_backup_type.currentText(),
            storage_type_id=stid,
            storage_type_label=self.cmb_storage_type.currentText(),
            jalali_year=jy,
            parent=self,
        )
        if dlg.exec():
            self.reload_master_combos()
            self.sync_calendar_with_selection()
            self.refresh_table()

    # ------------------------------------------------------------------ جدول سوابق و فیلترها
    def reset_filters(self):
        for cmb, idx in (
            (self.f_year, 0),
            (self.f_month_from, 0),
            (self.f_month_to, 11),
            (self.f_service, 0),
            (self.f_operator, 0),
            (self.f_backup_type, 0),
            (self.f_storage_type, 0),
            (self.cmb_sort, 0),
        ):
            cmb.blockSignals(True)
            cmb.setCurrentIndex(idx)
            cmb.blockSignals(False)
        self.txt_search.clear()
        self._reset_page_and_refresh()

    def _reset_page_and_refresh(self, *_):
        self._current_page = 1
        self.refresh_table()

    def _go_page(self, new_page: int):
        if 1 <= new_page <= self._total_pages:
            self._current_page = new_page
            self.refresh_table()

    def refresh_table(self):
        res = bss.query_sheets(
            self.db,
            jalali_year=self.f_year.currentData(),
            month_from=self.f_month_from.currentData(),
            month_to=self.f_month_to.currentData(),
            service_id=self.f_service.currentData(),
            operator_id=self.f_operator.currentData(),
            backup_type_id=self.f_backup_type.currentData(),
            storage_type_id=self.f_storage_type.currentData(),
            search=self.txt_search.text(),
            sort_by=self.cmb_sort.currentData() or "ym_desc",
            page=self._current_page,
            page_size=PAGE_SIZE,
        )
        end_read_transaction(self.db)

        self._page_items = res["items"]
        self._all_filtered = res["all_filtered"]
        self._current_page = res["page"]
        self._total_pages = res["total_pages"]

        self.kpi_labels["sheets"].setText(jalali.to_persian_digits(res["total_sheets"]))
        self.kpi_labels["days"].setText(jalali.to_persian_digits(res["total_backup_days"]))
        self.kpi_labels["services"].setText(jalali.to_persian_digits(res["covered_services"]))

        offset = (self._current_page - 1) * PAGE_SIZE

        def _fill():
            self.table.setRowCount(len(self._page_items))
            for r, sh in enumerate(self._page_items):
                days = sh.checked_day_numbers()
                days_preview = "، ".join(jalali.to_persian_digits(d) for d in days[:18])
                if len(days) > 18:
                    days_preview += f" ... (+{jalali.to_persian_digits(len(days) - 18)})"

                svc_txt = (
                    f"{sh.service_code_snapshot} — {sh.service_title_snapshot}"
                    if sh.service_code_snapshot
                    else sh.service_title_snapshot
                )
                ym_txt = jalali.month_label(sh.jalali_year, sh.jalali_month)

                cells = [
                    (jalali.to_persian_digits(offset + r + 1), Qt.AlignCenter),
                    (ym_txt, Qt.AlignCenter),
                    (svc_txt, Qt.AlignRight | Qt.AlignVCenter),
                    (sh.backup_type_snapshot, Qt.AlignCenter),
                    (sh.storage_type_snapshot, Qt.AlignCenter),
                    (sh.operator_title_snapshot, Qt.AlignCenter),
                    (jalali.to_persian_digits(len(days)), Qt.AlignCenter),
                    (days_preview or "—", Qt.AlignRight | Qt.AlignVCenter),
                ]
                for col, (txt, align) in enumerate(cells):
                    item = QTableWidgetItem(txt)
                    item.setTextAlignment(align)
                    self.table.setItem(r, col, item)

        fast_populate_table(self.table, _fill)

        self.lbl_page_info.setText(
            f"صفحه {jalali.to_persian_digits(self._current_page)} از "
            f"{jalali.to_persian_digits(self._total_pages)}  |  "
            f"تعداد برگه‌ها: {jalali.to_persian_digits(res['total_sheets'])}  |  "
            f"کل روزهای بکاپ: {jalali.to_persian_digits(res['total_backup_days'])}"
        )
        self.btn_prev_page.setEnabled(self._current_page > 1)
        self.btn_next_page.setEnabled(self._current_page < self._total_pages)

    def _selected_sheet(self):
        sel = self.table.selectionModel().selectedRows()
        row = sel[0].row() if sel else self.table.currentRow()
        if 0 <= row < len(self._page_items):
            return self._page_items[row]
        return None

    def show_selected_details(self):
        sh = self._selected_sheet()
        if not sh:
            QMessageBox.information(self, "توجه", "ابتدا یک برگه را از جدول پایین انتخاب کنید.")
            return
        SheetDetailDialog(sh, self).exec()

    def load_selected_into_form(self):
        sh = self._selected_sheet()
        if not sh:
            QMessageBox.information(self, "توجه", "ابتدا یک برگه را از جدول پایین انتخاب کنید.")
            return
        self._syncing_form = True
        try:
            for cmb, val, label in (
                (
                    self.cmb_service,
                    sh.service_id,
                    (
                        f"{sh.service_code_snapshot} — {sh.service_title_snapshot}"
                        if sh.service_code_snapshot
                        else sh.service_title_snapshot
                    ),
                ),
                (self.cmb_operator, sh.operator_id, sh.operator_title_snapshot),
                (self.cmb_backup_type, sh.backup_type_id, sh.backup_type_snapshot),
                (self.cmb_storage_type, sh.storage_type_id, sh.storage_type_snapshot),
            ):
                idx = cmb.findData(val)
                if idx < 0:
                    cmb.addItem(f"{label} (غیرفعال)", val)
                    idx = cmb.findData(val)
                cmb.setCurrentIndex(idx)

            idx_y = self.cmb_year.findData(sh.jalali_year)
            if idx_y < 0:
                self.cmb_year.addItem(jalali.to_persian_digits(sh.jalali_year), sh.jalali_year)
                idx_y = self.cmb_year.findData(sh.jalali_year)
            self.cmb_year.setCurrentIndex(idx_y)
            self.cmb_month.setCurrentIndex(sh.jalali_month - 1)
        finally:
            self._syncing_form = False
        self.sync_calendar_with_selection()

    def delete_selected_sheet(self):
        sh = self._selected_sheet()
        if not sh:
            QMessageBox.information(self, "توجه", "ابتدا یک برگه را از جدول پایین انتخاب کنید.")
            return
        ym_fa = jalali.month_label(sh.jalali_year, sh.jalali_month)
        confirm = QMessageBox.question(
            self,
            "تأیید حذف برگه",
            f"آیا از حذف برگه بکاپ «{sh.service_title_snapshot}» مربوط به «{ym_fa}» مطمئن هستید؟",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        try:
            bss.delete_monthly_sheet(self.db, sh.id, auth_account=self.auth_username)
            self.sync_calendar_with_selection()
            self.refresh_table()
            QMessageBox.information(self, "موفق", "برگه مورد نظر حذف شد.")
        except ValidationError as exc:
            QMessageBox.warning(self, "خطا", str(exc))

    # ------------------------------------------------------------------ ساخت DTO گزارش ممیزی
    def _build_current_audit_report(self):
        fy = self.f_year.currentData()
        m_from = self.f_month_from.currentData() or 1
        m_to = self.f_month_to.currentData() or 12
        lo, hi = min(m_from, m_to), max(m_from, m_to)
        m_txt = f"{jalali.month_name(lo)} تا {jalali.month_name(hi)}"
        if fy is not None:
            period_label = f"سال {fy} ({m_txt})"
        else:
            period_label = f"همه سال‌ها ({m_txt})"

        parts = []
        if self.f_service.currentData() is not None:
            parts.append(f"سرویس: {self.f_service.currentText()}")
        if self.f_operator.currentData() is not None:
            parts.append(f"کارشناس: {self.f_operator.currentText()}")
        if self.f_backup_type.currentData() is not None:
            parts.append(f"نوع بکاپ: {self.f_backup_type.currentText()}")
        if self.f_storage_type.currentData() is not None:
            parts.append(f"بستر: {self.f_storage_type.currentText()}")
        filter_summary = " | ".join(parts) if parts else "همه سرویس‌ها و انواع بکاپ"

        return report_service.build_periodic_audit_report(
            self._all_filtered,
            period_label=period_label,
            filter_summary=filter_summary,
            generated_by_account=self.auth_username,
        )

    def open_periodic_report_dialog(self):
        from ui.periodic_report_dialog import PeriodicReportDialog

        rep = self._build_current_audit_report()
        PeriodicReportDialog(rep, self).exec()

    def export_pdf_direct(self):
        if not self._all_filtered:
            QMessageBox.information(self, "توجه", "هیچ رکوردی در فیلتر فعلی برای خروجی PDF وجود ندارد.")
            return
        from reports.print_pdf_exporter import default_pdf_filename, export_report_to_pdf

        rep = self._build_current_audit_report()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "ذخیره گزارش ممیزی PDF",
            default_pdf_filename(self.f_year.currentData()),
            "PDF Files (*.pdf)",
        )
        if not path:
            return
        try:
            export_report_to_pdf(rep, path)
            QMessageBox.information(self, "موفق", f"فایل PDF ممیزی با موفقیت ذخیره شد:\n{path}")
        except Exception as exc:
            log.exception("PDF export failed")
            QMessageBox.critical(self, "خطا", f"تولید فایل PDF با خطا مواجه شد:\n{exc}")

    def export_excel_direct(self):
        if not self._all_filtered:
            QMessageBox.information(self, "توجه", "هیچ رکوردی در فیلتر فعلی برای خروجی Excel وجود ندارد.")
            return
        from reports.excel_exporter import default_excel_filename, export_report_to_excel

        rep = self._build_current_audit_report()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "ذخیره گزارش ممیزی Excel",
            default_excel_filename(self.f_year.currentData()),
            "Excel Files (*.xlsx)",
        )
        if not path:
            return
        run_export_task(
            self,
            lambda: export_report_to_excel(rep, path),
            success_message=f"فایل Excel ممیزی با موفقیت ایجاد شد:\n{path}",
            error_prefix="خطا در تولید فایل اکسل",
        )
