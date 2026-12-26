"""سیستم تم مرکزی برنامه (روشن / تیره) — ۱۰۰٪ هم‌هویت با برنامه مرجع ITServiceLog."""
import os
import tempfile

from PySide6.QtCore import QObject, QPointF, QSettings, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication, QPushButton

LIGHT = {
    "bg": "#F1F5F9",
    "surface": "#FFFFFF",
    "surface_alt": "#F8FAFC",
    "surface_muted": "#F1F5F9",
    "border": "#E2E8F0",
    "border_strong": "#CBD5E1",
    "text": "#1E293B",
    "text_muted": "#64748B",
    "primary": "#2563EB",
    "primary_hover": "#1D4ED8",
    "primary_press": "#1E40AF",
    "on_primary": "#FFFFFF",
    "success": "#10B981",
    "success_hover": "#059669",
    "danger": "#EF4444",
    "danger_hover": "#DC2626",
    "input_bg": "#FFFFFF",
    "selection_bg": "#DBEAFE",
    "selection_text": "#1E40AF",
    "warning": "#D97706",
    "progress_chunk": "#93C5FD",
    "progress_done": "#6EE7B7",
    "chip_primary_bg": "#DBEAFE",
    "chip_primary_fg": "#1D4ED8",
    "chip_success_bg": "#D1FAE5",
    "chip_success_fg": "#047857",
    "chip_warning_bg": "#FEF3C7",
    "chip_warning_fg": "#B45309",
    "chip_danger_bg": "#FEE2E2",
    "chip_danger_fg": "#B91C1C",
    "chip_muted_bg": "#F1F5F9",
    "chip_muted_fg": "#475569",
    "friday_bg": "#FFF1F2",
    "friday_fg": "#BE123C",
}

DARK = {
    "bg": "#0F172A",
    "surface": "#1E293B",
    "surface_alt": "#243449",
    "surface_muted": "#334155",
    "border": "#334155",
    "border_strong": "#475569",
    "text": "#E2E8F0",
    "text_muted": "#94A3B8",
    "primary": "#3B82F6",
    "primary_hover": "#60A5FA",
    "primary_press": "#2563EB",
    "on_primary": "#FFFFFF",
    "success": "#10B981",
    "success_hover": "#34D399",
    "danger": "#EF4444",
    "danger_hover": "#F87171",
    "input_bg": "#16233B",
    "selection_bg": "#1E3A8A",
    "selection_text": "#DBEAFE",
    "warning": "#F59E0B",
    "progress_chunk": "#1D4ED8",
    "progress_done": "#047857",
    "chip_primary_bg": "#1E3A8A",
    "chip_primary_fg": "#93C5FD",
    "chip_success_bg": "#064E3B",
    "chip_success_fg": "#6EE7B7",
    "chip_warning_bg": "#78350F",
    "chip_warning_fg": "#FCD34D",
    "chip_danger_bg": "#7F1D1D",
    "chip_danger_fg": "#FCA5A5",
    "chip_muted_bg": "#334155",
    "chip_muted_fg": "#CBD5E1",
    "friday_bg": "#3B1824",
    "friday_fg": "#FDA4AF",
}

_QSS_TEMPLATE = """
* {
    font-family: 'Segoe UI', 'Tahoma', 'Vazirmatn', 'Iran Sans', sans-serif;
    font-size: 13px;
    outline: none;
}

QWidget {
    background-color: %(bg)s;
    color: %(text)s;
}

QMainWindow, QDialog {
    background-color: %(bg)s;
}

QToolTip {
    background-color: %(surface)s;
    color: %(text)s;
    border: 1px solid %(border)s;
    border-radius: 6px;
    padding: 6px 8px;
}

QGroupBox {
    background-color: %(surface)s;
    border: 1px solid %(border)s;
    border-radius: 12px;
    margin-top: 16px;
    padding: 16px 14px 14px 14px;
    font-weight: bold;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top right;
    right: 14px;
    padding: 2px 8px;
    color: %(text_muted)s;
}

QFrame#Card {
    background-color: %(surface)s;
    border: 1px solid %(border)s;
    border-radius: 12px;
}

QFrame#SubCard {
    background-color: %(surface_alt)s;
    border: 1px solid %(border)s;
    border-radius: 10px;
}

QWidget#Transparent { background: transparent; }
QScrollArea#Transparent { background: transparent; border: none; }

QLabel { background: transparent; color: %(text)s; }
QLabel#PageTitle    { font-size: 21px; font-weight: bold; color: %(text)s; }
QLabel#SectionTitle { font-size: 15px; font-weight: bold; color: %(text)s; }
QLabel#FieldLabel   { color: %(text_muted)s; font-size: 12px; font-weight: bold; }
QLabel#Muted        { color: %(text_muted)s; font-size: 12px; }

QPushButton {
    background-color: %(primary)s;
    color: %(on_primary)s;
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-weight: bold;
}
QPushButton:hover   { background-color: %(primary_hover)s; }
QPushButton:pressed { background-color: %(primary_press)s; }
QPushButton:disabled { background-color: %(border_strong)s; color: %(text_muted)s; }

QPushButton[variant="success"] { background-color: %(success)s; }
QPushButton[variant="success"]:hover { background-color: %(success_hover)s; }

QPushButton[variant="danger"] { background-color: %(danger)s; }
QPushButton[variant="danger"]:hover { background-color: %(danger_hover)s; }

QPushButton[variant="ghost"] {
    background-color: transparent;
    color: %(text)s;
    border: 1px solid %(border_strong)s;
}
QPushButton[variant="ghost"]:hover { background-color: %(surface_alt)s; }

QPushButton#QuickBtn {
    background-color: %(surface_alt)s;
    color: %(text)s;
    border: 1px solid %(border_strong)s;
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 12px;
    font-weight: bold;
}
QPushButton#QuickBtn:hover {
    background-color: %(selection_bg)s;
    color: %(selection_text)s;
    border: 1px solid %(primary)s;
}

/* خانه‌های روز تقویم تیک‌خور ماهانه */
QPushButton#DayTile {
    background-color: %(surface_alt)s;
    color: %(text)s;
    border: 1px solid %(border_strong)s;
    border-radius: 10px;
    padding: 4px 6px;
    font-size: 13px;
    font-weight: bold;
    text-align: center;
}
QPushButton#DayTile[friday="true"] {
    background-color: %(friday_bg)s;
    color: %(friday_fg)s;
    border: 1px solid %(border_strong)s;
}
QPushButton#DayTile:hover {
    border: 1.5px solid %(primary)s;
    background-color: %(selection_bg)s;
    color: %(selection_text)s;
}
QPushButton#DayTile:checked {
    background-color: %(success)s;
    color: #FFFFFF;
    border: 2px solid %(success_hover)s;
}
QPushButton#DayTile:checked:hover {
    background-color: %(success_hover)s;
    color: #FFFFFF;
}

QPushButton#ThemeToggle {
    background-color: %(surface_alt)s;
    color: %(text)s;
    border: 1px solid %(border)s;
    border-radius: 8px;
    padding: 0;
    font-size: 16px;
    font-weight: normal;
}
QPushButton#ThemeToggle:hover { background-color: %(surface_muted)s; }

QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {
    background-color: %(input_bg)s;
    color: %(text)s;
    border: 1px solid %(border)s;
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 20px;
    selection-background-color: %(primary)s;
    selection-color: %(on_primary)s;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid %(primary)s;
}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover { border: 1px solid %(border_strong)s; }
QLineEdit::placeholder { color: %(text_muted)s; }
QComboBox::drop-down { border: none; width: 26px; }

QComboBox QAbstractItemView {
    background-color: %(surface)s;
    color: %(text)s;
    border: 1px solid %(border)s;
    border-radius: 8px;
    padding: 4px;
    selection-background-color: %(primary)s;
    selection-color: %(on_primary)s;
    outline: none;
}

QTabWidget::pane {
    border: 1px solid %(border)s;
    border-radius: 12px;
    top: -1px;
    background-color: %(bg)s;
}
QTabBar::tab {
    background: transparent;
    color: %(text_muted)s;
    padding: 9px 16px;
    margin: 4px 2px 0 2px;
    border: none;
    border-radius: 8px;
    font-weight: bold;
}
QTabBar::tab:hover    { color: %(text)s; background-color: %(surface_alt)s; }
QTabBar::tab:selected { color: %(primary)s; background-color: %(surface)s; }

QTableWidget, QTableView {
    background-color: %(surface)s;
    alternate-background-color: %(surface_alt)s;
    color: %(text)s;
    border: 1px solid %(border)s;
    border-radius: 12px;
    gridline-color: %(border)s;
    selection-background-color: %(selection_bg)s;
    selection-color: %(selection_text)s;
}
QTableWidget::item, QTableView::item { padding: 4px 6px; }
QHeaderView::section {
    background-color: %(surface_muted)s;
    color: %(text_muted)s;
    font-weight: bold;
    padding: 8px;
    border: none;
    border-bottom: 1px solid %(border)s;
}
QTableCornerButton::section { background-color: %(surface_muted)s; border: none; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 4px; }
QScrollBar::handle:vertical {
    background: %(border_strong)s; border-radius: 5px; min-height: 30px;
}
QScrollBar::handle:vertical:hover { background: %(text_muted)s; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 4px; }
QScrollBar::handle:horizontal {
    background: %(border_strong)s; border-radius: 5px; min-width: 30px;
}
QScrollBar::handle:horizontal:hover { background: %(text_muted)s; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QMenu {
    background-color: %(surface)s;
    border: 1px solid %(border)s;
    border-radius: 8px;
    padding: 4px;
}
QMenu::item { padding: 6px 20px; border-radius: 6px; }
QMenu::item:selected { background-color: %(primary)s; color: %(on_primary)s; }
QMessageBox { background-color: %(surface)s; }

QLabel#Chip { border-radius: 10px; padding: 3px 12px; font-size: 12px; font-weight: bold; }
QLabel#Chip[tone="primary"] { background-color: %(chip_primary_bg)s; color: %(chip_primary_fg)s; }
QLabel#Chip[tone="success"] { background-color: %(chip_success_bg)s; color: %(chip_success_fg)s; }
QLabel#Chip[tone="warning"] { background-color: %(chip_warning_bg)s; color: %(chip_warning_fg)s; }
QLabel#Chip[tone="danger"]  { background-color: %(chip_danger_bg)s;  color: %(chip_danger_fg)s; }
QLabel#Chip[tone="muted"]   { background-color: %(chip_muted_bg)s;   color: %(chip_muted_fg)s; }

QLabel#StatValue { font-size: 24px; font-weight: bold; color: %(text)s; }
QLabel#StatValue[tone="primary"] { color: %(chip_primary_fg)s; }
QLabel#StatValue[tone="success"] { color: %(chip_success_fg)s; }
QLabel#StatValue[tone="warning"] { color: %(chip_warning_fg)s; }

QLabel#WeekdayHeader {
    background-color: %(surface_muted)s;
    color: %(text_muted)s;
    border-radius: 6px;
    padding: 5px 4px;
    font-size: 12px;
    font-weight: bold;
}
QLabel#WeekdayHeader[friday="true"] {
    background-color: %(friday_bg)s;
    color: %(friday_fg)s;
}
"""

_ICON_QSS = """
QComboBox::down-arrow {
    image: url("%(chevron_down)s");
    width: 10px;
    height: 10px;
}
QComboBox::down-arrow:disabled {
    image: url("%(chevron_down_faint)s");
    width: 10px;
    height: 10px;
}
"""


def _chevron_icons(palette: dict):
    shapes = {
        "chevron_down": ([(8, 12), (16, 20), (24, 12)], palette["text_muted"]),
        "chevron_down_faint": ([(8, 12), (16, 20), (24, 12)], palette["border_strong"]),
    }
    try:
        folder = os.path.join(tempfile.gettempdir(), "BKISO-theme")
        os.makedirs(folder, exist_ok=True)
        paths = {}
        for key, (points, color) in shapes.items():
            path = os.path.join(folder, f"{key}-{color.lstrip('#').lower()}.png")
            if not os.path.exists(path):
                img = QImage(32, 32, QImage.Format_ARGB32)
                img.fill(Qt.transparent)
                painter = QPainter(img)
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setPen(
                    QPen(QColor(color), 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
                )
                painter.drawPolyline([QPointF(x, y) for x, y in points])
                painter.end()
                tmp_path = f"{path}.{os.getpid()}.tmp"
                if not img.save(tmp_path, "PNG"):
                    return None
                os.replace(tmp_path, path)
            paths[key] = path.replace("\\", "/")
        return paths
    except Exception:
        return None


def build_stylesheet(palette: dict, icons: dict = None) -> str:
    qss = _QSS_TEMPLATE % palette
    if icons:
        qss += _ICON_QSS % icons
    return qss


class _ThemeManager(QObject):
    changed = Signal(str)

    def __init__(self):
        super().__init__()
        self._settings = QSettings("BKISO", "BKISO")
        name = self._settings.value("theme", "light")
        self._name = name if name in ("light", "dark") else "light"

    @property
    def name(self) -> str:
        return self._name

    @property
    def is_dark(self) -> bool:
        return self._name == "dark"

    @property
    def palette(self) -> dict:
        return DARK if self.is_dark else LIGHT

    def apply(self):
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(self.palette, _chevron_icons(self.palette)))

    def set_theme(self, name: str):
        if name not in ("light", "dark") or name == self._name:
            return
        self._name = name
        self._settings.setValue("theme", name)
        self.apply()
        self.changed.emit(name)

    def toggle(self):
        self.set_theme("light" if self.is_dark else "dark")


theme = _ThemeManager()


def set_variant(button: QPushButton, variant: str):
    button.setProperty("variant", variant)
    button.style().unpolish(button)
    button.style().polish(button)


def set_tone(widget, tone: str):
    if widget.property("tone") == tone:
        return
    widget.setProperty("tone", tone)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def tone_color(tone: str) -> str:
    return theme.palette.get(f"chip_{tone}_fg", theme.palette["text"])


def make_theme_toggle(size: int = 34) -> QPushButton:
    btn = QPushButton()
    btn.setObjectName("ThemeToggle")
    btn.setCursor(Qt.PointingHandCursor)
    side = max(size, btn.fontMetrics().height() + 14)
    btn.setMinimumSize(side, side)
    btn.setMaximumSize(side + 4, side + 4)

    def refresh_icon():
        btn.setText("☀" if theme.is_dark else "🌙")
        btn.setToolTip("تغییر به حالت روشن" if theme.is_dark else "تغییر به حالت تیره")

    def on_click():
        theme.toggle()
        refresh_icon()

    btn.clicked.connect(on_click)
    refresh_icon()
    return btn
