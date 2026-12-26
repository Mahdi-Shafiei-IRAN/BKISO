"""ویجت‌های کمکی مشترک، مقیاس‌پذیری High-DPI و جدول سازگار با RTL."""
from PySide6.QtCore import QItemSelection, QItemSelectionModel, QRect, QTimer, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QApplication,
    QHeaderView,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QTableWidget,
    QWidget,
)


def available_screen_geometry(widget: QWidget = None) -> QRect:
    screen = None
    if widget is not None:
        screen = widget.screen()
        if screen is None and widget.parentWidget() is not None:
            screen = widget.parentWidget().screen()
    if screen is None:
        screen = QApplication.primaryScreen()
    if screen is not None:
        return screen.availableGeometry()
    return QRect(0, 0, 1366, 720)


def apply_responsive_window_bounds(
    window: QWidget,
    preferred_w: int,
    preferred_h: int,
    min_w: int = 420,
    min_h: int = 340,
    resize: bool = True,
):
    avail = available_screen_geometry(window)
    max_min_w = max(320, int(avail.width() * 0.90))
    max_min_h = max(280, int(avail.height() * 0.88))
    eff_min_w = min(min_w, max_min_w)
    eff_min_h = min(min_h, max_min_h)
    window.setMinimumSize(eff_min_w, eff_min_h)
    if resize:
        target_w = max(eff_min_w, min(preferred_w, max(eff_min_w, avail.width() - 40)))
        target_h = max(eff_min_h, min(preferred_h, max(eff_min_h, avail.height() - 48)))
        window.resize(target_w, target_h)


def configure_responsive_table(table, min_row_height: int = 36, extra_padding: int = 16):
    vh = table.verticalHeader()
    row_h = max(min_row_height, table.fontMetrics().height() + extra_padding)
    vh.setMinimumSectionSize(row_h)
    vh.setDefaultSectionSize(row_h)
    return row_h


def prevent_vertical_crush(container: QWidget):
    hp = container.sizePolicy().horizontalPolicy()
    container.setSizePolicy(hp, QSizePolicy.Maximum)
    for lbl in container.findChildren(QLabel):
        lhp = lbl.sizePolicy().horizontalPolicy()
        lbl.setSizePolicy(lhp, QSizePolicy.Minimum)
        min_h = max(lbl.sizeHint().height(), lbl.fontMetrics().height() + 6)
        if lbl.minimumHeight() < min_h:
            lbl.setMinimumHeight(min_h)


def fast_populate_table(table, fill_fn):
    header = table.horizontalHeader()
    col_count = table.columnCount()
    saved_modes = [header.sectionResizeMode(i) for i in range(col_count)]
    was_updates = table.updatesEnabled()
    was_blocked = table.signalsBlocked()
    was_sorting = table.isSortingEnabled()

    table.setUpdatesEnabled(False)
    table.blockSignals(True)
    if was_sorting:
        table.setSortingEnabled(False)
    try:
        for i, mode in enumerate(saved_modes):
            if mode == QHeaderView.ResizeToContents:
                header.setSectionResizeMode(i, QHeaderView.Fixed)
        table.clearSelection()
        table.setRowCount(0)
        fill_fn()
        if isinstance(table, RtlTableWidget):
            table.prepare_checks()
    finally:
        for i, mode in enumerate(saved_modes):
            if mode == QHeaderView.ResizeToContents:
                header.setSectionResizeMode(i, mode)
        if was_sorting:
            table.setSortingEnabled(True)
        table.blockSignals(was_blocked)
        table.setUpdatesEnabled(was_updates)


def bind_debounced_search(line_edit: QLineEdit, callback, delay_ms: int = 150) -> QTimer:
    timer = QTimer(line_edit)
    timer.setSingleShot(True)
    timer.timeout.connect(callback)
    state = {"user_edited": False}

    def _on_edited(*_):
        state["user_edited"] = True
        timer.start(delay_ms)

    def _on_changed(*_):
        if state["user_edited"]:
            state["user_edited"] = False
            return
        timer.stop()
        callback()

    line_edit.textEdited.connect(_on_edited)
    line_edit.textChanged.connect(_on_changed)
    return timer


class StableComboBox(QComboBox):
    def wheelEvent(self, event):
        event.ignore()


class RtlTableWidget(QTableWidget):
    """رفع باگ انتخاب سطر QTableWidget در چیدمان راست‌به‌چپ (RTL) Qt."""

    def selection_control(self, output=False):
        self.setSelectionMode(QAbstractItemView.MultiSelection)
        self.select_all = QCheckBox()
        self.output_selection = output
        self.select_all.clicked.connect(self._toggle_all)
        self._update_control()
        return self.select_all

    def _toggle_all(self):
        if len(self.selectionModel().selectedRows()) == self.rowCount():
            self.clearSelection()
        else:
            self.selectAll()

    def _update_control(self):
        if not hasattr(self, "select_all"):
            return
        count = len(self.selectionModel().selectedRows())
        total = self.rowCount()
        self.select_all.setEnabled(total > 0)
        state = Qt.Unchecked if not count else Qt.Checked if count == total else Qt.PartiallyChecked
        self.select_all.setCheckState(state)
        label = f"انتخاب همه  ({count} از {total})"
        if self.output_selection:
            label += "   |   خروجی: " + ("ردیف‌های تیک‌خورده" if count else "همه ردیف‌ها")
        self.select_all.setText(label)

    def prepare_checks(self):
        for row in range(self.rowCount()):
            item = self.item(row, 0)
            # The selection model handles clicks anywhere on a row, including its indicator.
            item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
        self._update_control()

    def selectionChanged(self, selected, deselected):
        for ranges, state in ((deselected, Qt.Unchecked), (selected, Qt.Checked)):
            for span in ranges:
                for row in range(span.top(), span.bottom() + 1):
                    item = self.item(row, 0)
                    if item is not None:
                        item.setCheckState(state)
        self._update_control()
        super().selectionChanged(selected, deselected)

    def selectRow(self, row: int):
        if self.columnCount() == 0 or not (0 <= row < self.rowCount()):
            return
        model = self.model()
        sel = QItemSelection(model.index(row, 0), model.index(row, self.columnCount() - 1))
        self.selectionModel().select(
            sel, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows
        )
        self.selectionModel().setCurrentIndex(
            model.index(row, 0), QItemSelectionModel.Current | QItemSelectionModel.Rows
        )
