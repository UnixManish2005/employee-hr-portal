"""
A report is a title, the filters used, typed columns, rows and optional totals.
The same Report object is rendered as an HTML preview, a PDF (ReportLab) and an
Excel workbook (OpenPyXL), so the three never disagree.
"""
import datetime
import io
from dataclasses import dataclass, field
from decimal import Decimal

from django.utils import timezone

from core.money import format_inr

# Column kinds decide formatting in every output.
TEXT, LONGTEXT, DATE, INT, DAYS, MONEY, PERCENT = "text", "longtext", "date", "int", "days", "money", "percent"
NUMERIC = {INT, DAYS, MONEY, PERCENT}


@dataclass
class Column:
    key: str
    label: str
    kind: str = TEXT
    width: float = 1.0  # relative width in the PDF

    @property
    def numeric(self):
        return self.kind in NUMERIC


@dataclass
class Report:
    slug: str
    title: str
    columns: list
    rows: list = field(default_factory=list)        # list of dicts keyed by column key
    filters: list = field(default_factory=list)     # [(label, value)]
    summary: list = field(default_factory=list)     # [(label, display value)]
    totals: dict | None = None                      # {column key: value}; first column gets "Total"
    filename_suffix: str = ""
    note: str = ""
    generated_by: str = ""
    generated_at: datetime.datetime = field(default_factory=timezone.now)

    @property
    def filename_base(self):
        return f"{self.slug}-{self.filename_suffix}" if self.filename_suffix else self.slug

    def cells(self, row):
        return [(column, row.get(column.key)) for column in self.columns]

    @property
    def totals_cells(self):
        if not self.totals:
            return []
        return [(column, self.totals.get(column.key, "Total" if index == 0 else None))
                for index, column in enumerate(self.columns)]


def display(value, kind, currency=False):
    """Text for HTML and PDF."""
    if value is None or value == "":
        return "—" if kind in NUMERIC else ""
    if kind == DATE:
        return f"{value:%d %b %Y}"
    if kind == MONEY:
        return format_inr(value, symbol="₹" if currency else "")
    if kind == DAYS:
        text = f"{Decimal(value):.1f}"
        return text[:-2] if text.endswith(".0") else text
    if kind == PERCENT:
        return f"{Decimal(value):.1f}%"
    return str(value)


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def to_pdf(report, company_name=""):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle
    # Bandit B406: escapes text for ReportLab output; nothing is parsed
    from xml.sax.saxutils import escape  # nosec B406

    navy, grid, zebra, muted = (colors.HexColor(c) for c in ("#1b2a4a", "#c9d3e3", "#f4f7fb", "#5b6678"))
    buffer = io.BytesIO()
    page_size = landscape(A4) if len(report.columns) > 6 else A4
    doc = SimpleDocTemplate(buffer, pagesize=page_size, leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm, title=report.title,
                            author=company_name or "HR Portal")
    styles = getSampleStyleSheet()
    base = ParagraphStyle("b", parent=styles["Normal"], fontSize=8, leading=10)
    right = ParagraphStyle("r", parent=base, alignment=TA_RIGHT)
    head = ParagraphStyle("h", parent=base, textColor=colors.white, fontName="Helvetica-Bold")
    head_right = ParagraphStyle("hr", parent=head, alignment=TA_RIGHT)
    bold = ParagraphStyle("bo", parent=base, fontName="Helvetica-Bold")
    bold_right = ParagraphStyle("bor", parent=bold, alignment=TA_RIGHT)

    story = [
        Paragraph(escape(company_name or ""), ParagraphStyle("c", parent=base, fontSize=9, textColor=muted)),
        Paragraph(escape(report.title), ParagraphStyle("t", parent=base, fontSize=15, leading=19, textColor=navy,
                                                       fontName="Helvetica-Bold")),
    ]
    if report.filters:
        story.append(Paragraph(" · ".join(f"<b>{escape(k)}:</b> {escape(str(v))}" for k, v in report.filters), base))
    if report.summary:
        story.append(Paragraph(" · ".join(f"{escape(k)}: <b>{escape(str(v))}</b>" for k, v in report.summary), base))
    story.append(Spacer(1, 6))

    def cell(value, column, header=False, total=False):
        text = escape(column.label if header else display(value, column.kind))
        if column.kind == MONEY and header:
            text += " (INR)"
        style = (head_right if column.numeric else head) if header else (
            (bold_right if column.numeric else bold) if total else (right if column.numeric else base))
        return Paragraph(text, style)

    data = [[cell(None, c, header=True) for c in report.columns]]
    data += [[cell(v, c) for c, v in report.cells(row)] for row in report.rows]
    if report.totals:
        data.append([cell(v, c, total=True) for c, v in report.totals_cells])
    if not report.rows:
        data.append([Paragraph("No records match these filters.", base)] + [""] * (len(report.columns) - 1))

    total_weight = sum(c.width for c in report.columns)
    widths = [doc.width * c.width / total_weight for c in report.columns]
    table = LongTable(data, colWidths=widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), navy),
        ("GRID", (0, 0), (-1, -1), 0.4, grid),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    for index in range(2, len(data), 2):
        style.append(("BACKGROUND", (0, index), (-1, index), zebra))
    if report.totals:
        style.append(("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#e8eef8")))
    if not report.rows:
        style.append(("SPAN", (0, 1), (-1, 1)))
    table.setStyle(TableStyle(style))
    story.append(table)
    if report.note:
        story += [Spacer(1, 6), Paragraph(escape(report.note), ParagraphStyle("n", parent=base, textColor=muted))]

    stamp = f"Generated {timezone.localtime(report.generated_at):%d %b %Y %H:%M}"
    if report.generated_by:
        stamp += f" by {report.generated_by}"

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(muted)
        canvas.drawString(document.leftMargin, 8 * mm, stamp)
        canvas.drawRightString(page_size[0] - document.rightMargin, 8 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------
NUMBER_FORMATS = {INT: "0", DAYS: "0.0", MONEY: "#,##0.00", PERCENT: "0.0", DATE: "dd-mmm-yyyy"}
FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


def _excel_value(value, kind):
    if value is None or value == "":
        return None
    if kind in NUMERIC:
        return float(value) if kind in (MONEY, DAYS, PERCENT) else int(value)
    if kind == DATE:
        return value
    return str(value)


def _set_text(cell, value):
    """Store text as text, so a value such as '=HYPERLINK(...)' typed into a form is never run as a formula."""
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"


def to_xlsx(report, company_name=""):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = report.title[:31]
    navy = "1B2A4A"
    thin = Side(style="thin", color="C9D3E3")

    row_index = 1
    for text, font in ((company_name, Font(color="5B6678")), (report.title, Font(bold=True, size=14, color=navy))):
        if text:
            _set_text(sheet.cell(row=row_index, column=1), text)
            sheet.cell(row=row_index, column=1).font = font
            row_index += 1
    for label, value in report.filters + report.summary:
        _set_text(sheet.cell(row=row_index, column=1), label)
        sheet.cell(row=row_index, column=1).font = Font(bold=True)
        _set_text(sheet.cell(row=row_index, column=2), str(value))
        row_index += 1
    stamp = f"{timezone.localtime(report.generated_at):%d %b %Y %H:%M}" + (
        f" by {report.generated_by}" if report.generated_by else "")
    _set_text(sheet.cell(row=row_index, column=1), "Generated")
    sheet.cell(row=row_index, column=1).font = Font(bold=True)
    _set_text(sheet.cell(row=row_index, column=2), stamp)
    row_index += 2

    header_row = row_index
    for col, column in enumerate(report.columns, start=1):
        cell = sheet.cell(row=header_row, column=col)
        _set_text(cell, column.label + (" (INR)" if column.kind == MONEY else ""))
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=navy)
        cell.alignment = Alignment(horizontal="right" if column.numeric else "left", vertical="center")
        cell.border = Border(bottom=thin)

    widths = [len(c.label) + (6 if c.kind == MONEY else 2) for c in report.columns]
    body = [report.cells(row) for row in report.rows]
    if report.totals:
        body.append(report.totals_cells)
    for offset, cells in enumerate(body, start=1):
        is_total = report.totals and offset == len(body)
        for col, (column, value) in enumerate(cells, start=1):
            cell = sheet.cell(row=header_row + offset, column=col)
            kind = TEXT if (is_total and col == 1) else column.kind
            excel_value = _excel_value(value, kind)
            if isinstance(excel_value, str):
                _set_text(cell, excel_value)
            else:
                cell.value = excel_value
            if kind in NUMBER_FORMATS:
                cell.number_format = NUMBER_FORMATS[kind]
            if column.kind == LONGTEXT:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            if is_total:
                cell.font = Font(bold=True)
                cell.fill = PatternFill("solid", fgColor="E8EEF8")
            widths[col - 1] = min(max(widths[col - 1], len(display(value, column.kind)) + 2), 50)

    for col, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(col)].width = width
    sheet.freeze_panes = sheet.cell(row=header_row + 1, column=1)
    if report.rows:
        last_data_row = header_row + len(report.rows)
        sheet.auto_filter.ref = f"A{header_row}:{get_column_letter(len(report.columns))}{last_data_row}"
    else:
        _set_text(sheet.cell(row=header_row + 1, column=1), "No records match these filters.")
    if report.note:
        _set_text(sheet.cell(row=header_row + len(body) + 2, column=1), report.note)
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.print_title_rows = f"{header_row}:{header_row}"

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
