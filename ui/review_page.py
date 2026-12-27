from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QHeaderView,
    QTableWidgetItem, QAbstractItemView, QMessageBox, QTextBrowser)
from database.connection import end_read_transaction
from services import review_service
from ui.widgets import RtlTableWidget, StableComboBox, fast_populate_table, configure_responsive_table
from utils.logger import log


class ReviewPage(QWidget):
    def __init__(self, db):
        super().__init__()
        self.db = db
        self.rows = []
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.table = RtlTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["تیک ناظر", "دوره", "کارشناس", "گزارش / مورد", "وضعیت و ناظر"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        configure_responsive_table(self.table, 44)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        self.filter = StableComboBox()
        self.filter.addItems(["در انتظار تأیید", "تأییدشده"])
        bar.addWidget(self.filter)
        self.all = self.table.selection_control()
        bar.addWidget(self.all)
        bar.addStretch()
        refresh = QPushButton("بازخوانی")
        refresh.clicked.connect(self.load_data)
        bar.addWidget(refresh)
        self.confirm = QPushButton("تأیید انتخاب‌ها")
        self.confirm.clicked.connect(self.approve)
        bar.addWidget(self.confirm)
        layout.addLayout(bar)
        layout.addWidget(self.table, 3)
        self.details = QTextBrowser()
        layout.addWidget(self.details, 1)
        self.table.currentCellChanged.connect(self.show_details)
        self.filter.currentIndexChanged.connect(self.load_data)

    def show_details(self, index, *_):
        if 0 <= index < len(self.rows):
            row = self.rows[index]
            self.details.setPlainText(f"{row.owner}  |  {row.period}  |  {row.title}\n{row.details}")

    def load_data(self):
        signed = bool(self.filter.currentIndex())
        self.confirm.setVisible(not signed)
        self.all.setVisible(not signed)
        self.table.setColumnHidden(0, signed)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection if signed else QAbstractItemView.MultiSelection)
        self.details.clear()
        self.rows = []
        try:
            self.rows = [r for r in review_service.queue(self.db) if bool(r.signed) == signed]
            end_read_transaction(self.db)
        except Exception:
            self.db.rollback()
            log.exception("Review queue")
            QMessageBox.warning(self, "صف تأیید", "دریافت گزارش‌ها ممکن نشد. دسترسی را بررسی کنید.")

        def fill():
            self.table.setRowCount(0)
            self.table.setRowCount(len(self.rows))
            for i, row in enumerate(self.rows):
                for j, value in enumerate((str(i+1), row.period, row.owner, row.title,
                                           ("✓ " + row.signed) if signed else "در انتظار")):
                    self.table.setItem(i, j, QTableWidgetItem(value))
        fast_populate_table(self.table, fill)
        self.details.setPlaceholderText("برای مشاهده جزئیات روی ردیف کلیک کنید." if self.rows else "موردی وجود ندارد.")

    def approve(self):
        selected = [self.rows[i.row()] for i in self.table.selectionModel().selectedRows()]
        if not selected:
            QMessageBox.information(self, "تأیید", "ردیف‌ها را تیک بزنید.")
            return
        if QMessageBox.question(self, "تأیید ناظر", f"{len(selected)} مورد انتخاب‌شده تأیید شود؟",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            review_service.approve(self.db, selected)
        except (ValueError, PermissionError) as exc:
            QMessageBox.warning(self, "تأیید نشد", str(exc))
        except Exception:
            log.exception("Approval")
            QMessageBox.warning(self, "خطا", "ذخیرهٔ تأییدها ممکن نشد.")
        self.load_data()
