from PySide6.QtWidgets import QTableWidget, QLineEdit, QHeaderView, QTableWidgetItem, QAbstractItemView
from services import periods
from ui.widgets import StableComboBox


class RestoreGrid(QTableWidget):
    def __init__(self, changed):
        super().__init__(15, len(periods.HEADERS))
        self.setHorizontalHeaderLabels(periods.HEADERS)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.verticalHeader().setDefaultSectionSize(48)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        for c, width in enumerate((136, 137, 130, 131, 127, 125, 85, 75)):
            self.setColumnWidth(c, width)
        self.horizontalHeader().setMinimumSectionSize(70)
        self.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        for r in range(self.rowCount()):
            for c in range(self.columnCount()):
                if c in periods.FIXED:
                    self.setItem(r, c, QTableWidgetItem(periods.FIXED[c]))
                elif c == 5:
                    edit = QLineEdit()
                    edit.textChanged.connect(changed)
                    self.setCellWidget(r, c, edit)
                else:
                    combo = StableComboBox()
                    combo.addItems(["", *periods.OPTIONS.get(c, ())])
                    combo.currentIndexChanged.connect(changed)
                    self.setCellWidget(r, c, combo)

    def populate(self, year, quarter, data):
        dates = periods.dates(year, quarter)
        for r in range(self.rowCount()):
            row = data["rows"][r] if data else [""]*8
            for c in (0, 2, 3, 4, 5):
                widget = self.cellWidget(r, c)
                if c == 0:
                    widget.clear()
                    widget.addItems(["", *dates])
                if c == 5:
                    widget.setText(row[c])
                else:
                    widget.setCurrentText(row[c])
        self.scrollToTop()

    def values(self):
        rows = []
        for r in range(self.rowCount()):
            row = [periods.FIXED[c] if c in periods.FIXED else
                   self.cellWidget(r, c).text().strip() if c == 5 else self.cellWidget(r, c).currentText()
                   for c in range(8)]
            rows.append(row if any(row[c] for c in (0,2,3,4,5)) else [""]*8)
        return rows
