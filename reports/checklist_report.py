"""One immutable checklist snapshot for preview, print, PDF and Excel."""
from dataclasses import dataclass
from math import ceil
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QTextLayout, QTextOption
from PySide6.QtPrintSupport import QPrinter
from reports.print_pdf_exporter import configure_audit_printer


@dataclass(frozen=True)
class Report:
    title: str
    period: str
    owner: str
    info: tuple
    headers: tuple
    rows: tuple
    draft: bool = False
    signed: tuple = ()
    restore: bool = False

    @property
    def result_index(self):
        return 5 if self.restore else 4

    def status(self, row):
        if not any(v.strip() for v in row[4:]):
            return "—"
        if self.draft:
            return "پیش‌نویس"
        return "تأیید شد" if row[0] in self.signed else "در انتظار"

    def output_rows(self):
        return [r + (self.status(r),) for r in self.rows]

    def summary(self):
        filled = sum(bool(r[self.result_index].strip()) for r in self.rows)
        count = sum(r[0] in self.signed for r in self.rows)
        return f"تأیید ناظر: {count}     تعداد موارد: {len(self.rows)}     دارای نتیجه: {filled}     بدون نتیجه: {len(self.rows)-filled}"

    def metadata(self):
        if self.restore:
            return "آزمون بازیابی اطلاعات • دوره سه‌ماهه"
        return "     |     ".join(f"{key}: {value or '—'}" for key, value in zip(
            ("نام مرکز", "محل استقرار", "ارزیاب", "تاریخ"), self.info))

    def heading(self):
        suffix = "   (پیش‌نویس)" if self.draft else ""
        return f"{self.title}   |   {self.period}   |   مالک فرم: {self.owner}{suffix}"


def new_printer():
    printer = QPrinter(QPrinter.HighResolution)
    configure_audit_printer(printer)
    return printer


def export_pdf(report, path):
    printer = new_printer()
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(str(path))
    render(report, printer)


def wrap(text, font, width):
    lines = []
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    option.setTextDirection(Qt.RightToLeft)
    for paragraph in str(text).split('\n'):
        encoded = paragraph.encode('utf-16-le')
        layout = QTextLayout(paragraph, font)
        layout.setTextOption(option)
        layout.beginLayout()
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(width)
            # Qt offsets count UTF-16 code units.
            start, length = line.textStart(), line.textLength()
            lines.append(encoded[2*start:2*(start+length)].decode('utf-16-le'))
        layout.endLayout()
        if not paragraph:
            lines.append("")
    return lines


def render(report, printer):
    painter = QPainter()
    if not painter.begin(printer):
        raise OSError("شروع چاپ ممکن نشد.")
    try:
        reports = (report,) if isinstance(report, Report) else report
        for index, current in enumerate(reports):
            if index and not printer.newPage():
                raise OSError("ایجاد صفحه جدید ممکن نشد.")
            painter.save()
            try:
                _render_period(current, printer, painter)
            finally:
                painter.restore()
    finally:
        painter.end()


def _render_period(report, printer, painter):
    rect = printer.pageRect(QPrinter.DevicePixel)
    width = 1500
    scale = rect.width()/width
    height = rect.height()/scale
    painter.scale(scale, scale)
    weights = (65,155,190,170,170,140,270,115,115,125) if report.restore else (66,140,238,195,103,158,92,155,119,117,117,112)
    widths = [v*width/sum(weights) for v in weights]
    ink, navy = QColor("#14304a"), QColor("#174569")
    def font(size, bold=False):
        f = QFont("Tahoma")
        f.setPixelSize(size)
        f.setBold(bold)
        return f

    normal, bold = font(16), font(16, True)
    def block(x, y, w, h, text, f, bg, fg=ink, align=Qt.AlignCenter):
        box = QRectF(x, y, w, h)
        painter.fillRect(box, bg)
        painter.setPen(QPen(QColor("#b8cbd7"), 1))
        painter.drawRect(box)
        painter.setPen(fg)
        painter.setFont(f)
        painter.drawText(box.adjusted(6, 1, -6, -1), int(align | Qt.TextForceRightToLeft), text)

    def strip(y, lines, f, bg, fg, line_height):
        h = len(lines)*line_height + 12
        block(0, y, width, h, "\n".join(lines), f, bg, fg)
        return y+h

    def page(number):
        if number > 1 and not printer.newPage():
            raise OSError("ایجاد صفحه جدید ممکن نشد.")
        y = strip(0, wrap(report.heading(), font(22, True), width-20),
                  font(22, True), navy, Qt.white, 31)
        y = strip(y, wrap(report.metadata(), normal, width-20), normal,
                  QColor("#e6f2f8"), ink, 24)
        y = strip(y, [report.summary()], normal, Qt.white, ink, 22)
        x = width
        for w, title in zip(widths, report.headers + ("تأیید ناظر",)):
            x -= w
            block(x, y, w, 62, "\n".join(wrap(title, bold, w-15)), bold, navy, Qt.white)
        block(0, height-34, width, 32, f"صفحه {number}      |      {report.period}      |      BKISO",
              normal, QColor("#e6f2f8"))
        if height-y < 175:
            raise ValueError("اطلاعات سربرگ بیش از ظرفیت صفحه است.")
        return y+62

    n = 1
    y = top = page(n)
    for i, row in enumerate(report.output_rows()):
        cells = [wrap(v, normal, w-16) for v,w in zip(row,widths)]
        count = max(map(len,cells))
        start = 0
        while start < count:
            capacity = int((height-48-y-14)//23)
            if capacity < 1 or (start == 0 and count > capacity and count <= int((height-48-top-14)//23)):
                n += 1
                y = page(n)
                capacity = int((height-48-y-14)//23)
            take = min(capacity, count-start)
            h = 14+take*23
            x = width
            for c,(lines,w) in enumerate(zip(cells,widths)):
                x -= w
                text = "\n".join(lines[start:start+take]) if c else str(row[0])
                align = Qt.AlignCenter if c in (0,4,6,9,10) else Qt.AlignRight | Qt.AlignVCenter
                block(x,y,w,h,text,normal,QColor("#f0f6fa") if i%2 else Qt.white,ink,align)
            start += take
            y += h


def export_excel(report, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter
    book = Workbook()
    sheet = book.active
    sheet.title = "گزارش اتاق سرور"
    sheet.sheet_view.rightToLeft = True
    sheet.freeze_panes = "B5"
    widths = (8,18,23,23,23,18,38,16,16,18) if report.restore else (8,25,48,38,19,32,16,30,21,17,17,18)
    for i,w in enumerate(widths,1):
        sheet.column_dimensions[get_column_letter(i)].width = w
    border = Side(style="thin", color="B7CAD7")
    for r, values in enumerate([(report.heading(),),(report.metadata(),),(report.summary(),),
                                report.headers + ("تأیید ناظر",),*report.output_rows()],1):
        if r < 4:
            sheet.merge_cells(start_row=r,end_row=r,start_column=1,end_column=len(widths))
        lines = 1
        for c, value in enumerate(values,1):
            cell = sheet.cell(r,c)
            cell.value = value
            if isinstance(value,str):
                cell.data_type = "s"
            dark = r in (1,4)
            cell.font = Font(name="Tahoma",size=13 if r==1 else 10,bold=dark,
                             color="FFFFFF" if dark else "173650")
            cell.alignment = Alignment(horizontal="center" if r<=4 or c==1 else "right",
                                       vertical="center",wrap_text=True,readingOrder=2)
            cell.fill = PatternFill("solid",fgColor="1F4E78" if dark else "EDF5FA" if r%2==0 else "FFFFFF")
            cell.border = Border(left=border,right=border,top=border,bottom=border)
            limit = 145 if r<4 else widths[c-1]*.8
            lines = max(lines,sum(max(1,ceil(len(v)/limit)) for v in str(value).split("\n")))
        sheet.row_dimensions[r].height = min(409,max(32,19*lines+12))
    sheet.auto_filter.ref = f"A4:{get_column_letter(len(widths))}{sheet.max_row}"
    sheet.print_title_rows = '1:4'
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    book.save(path)
