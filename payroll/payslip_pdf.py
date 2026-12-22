"""Build a one-page A4 payslip PDF with ReportLab. Returns the PDF as bytes."""
import io
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.models import SystemSetting
from core.money import amount_in_words, format_inr

NAVY = colors.HexColor("#1b2a4a")
LIGHT = colors.HexColor("#e8eef8")
GRID = colors.HexColor("#c9d3e3")
MUTED = colors.HexColor("#5b6678")


def _fmt_days(value):
    return f"{Decimal(value):.1f}".rstrip("0").rstrip(".")


def render_payslip(payroll, number):
    settings_row = SystemSetting.load()
    employee = payroll.employee
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
        title=f"Payslip {payroll.period_label} - {employee.full_name}", author=settings_row.company_name or "HR Portal",
    )
    styles = getSampleStyleSheet()
    normal = ParagraphStyle("n", parent=styles["Normal"], fontSize=9, leading=12)
    small = ParagraphStyle("s", parent=normal, fontSize=8, textColor=MUTED)
    company = ParagraphStyle("c", parent=normal, fontSize=15, leading=18, textColor=NAVY, fontName="Helvetica-Bold")
    title = ParagraphStyle("t", parent=normal, fontSize=11, textColor=NAVY, fontName="Helvetica-Bold", alignment=TA_RIGHT)
    right_small = ParagraphStyle("rs", parent=small, alignment=TA_RIGHT)
    width = doc.width

    story = []
    address = "<br/>".join((settings_row.company_address or "").splitlines())
    header = Table([[
        [Paragraph(settings_row.company_name or "Company", company), Paragraph(address, small)],
        [Paragraph(f"PAYSLIP · {payroll.period_label.upper()}", title),
         Paragraph(f"No. {number}", right_small)],
    ]], colWidths=[width * 0.6, width * 0.4])
    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), 1.5, NAVY),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
    ]))
    story += [header, Spacer(1, 8)]

    def label(text):
        return Paragraph(f"<font color='#5b6678'>{text}</font>", normal)

    details = [
        [label("Employee"), Paragraph(f"<b>{employee.full_name}</b>", normal),
         label("Employee ID"), Paragraph(employee.employee_id, normal)],
        [label("Department"), Paragraph(employee.department.name, normal),
         label("Designation"), Paragraph(employee.designation.title, normal)],
        [label("Date of joining"), Paragraph(f"{employee.joining_date:%d %b %Y}", normal),
         label("Pay period"), Paragraph(payroll.period_label, normal)],
        [label("Working days"), Paragraph(str(payroll.working_days), normal),
         label("Paid days"), Paragraph(_fmt_days(payroll.paid_days), normal)],
    ]
    if payroll.unpaid_leave_days or payroll.is_prorated:
        details.append([label("Unpaid leave days"), Paragraph(_fmt_days(payroll.unpaid_leave_days), normal),
                        label("Days employed"), Paragraph(f"{payroll.employed_days} of {payroll.working_days}", normal)])
    details_table = Table(details, colWidths=[width * 0.18, width * 0.32, width * 0.18, width * 0.32])
    details_table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, GRID),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f7f9fc")),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story += [details_table, Spacer(1, 10)]

    rows = [["Earnings", "Amount (INR)", "Deductions", "Amount (INR)"]]
    for e_label, e_amount, d_label, d_amount in payroll.breakdown_rows:
        rows.append([e_label, format_inr(e_amount) if e_amount else "", d_label, format_inr(d_amount) if d_amount else ""])
    if not payroll.breakdown.get("deductions"):
        rows[1][2] = "No deductions"
    rows.append(["Gross earnings", format_inr(payroll.gross_earnings), "Total deductions", format_inr(payroll.total_deductions)])
    pay_table = Table(rows, colWidths=[width * 0.32, width * 0.18, width * 0.32, width * 0.18])
    pay_table.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 9),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9),
        ("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 9),
        ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, -1), (-1, -1), LIGHT),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("ALIGN", (3, 0), (3, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.5, GRID),
        ("LINEAFTER", (1, 0), (1, -1), 1.2, NAVY),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story += [pay_table, Spacer(1, 10)]

    net = Table([
        [Paragraph("<b>NET PAY</b>", ParagraphStyle("np", parent=normal, textColor=colors.white, fontSize=11)),
         Paragraph(f"<b>INR {format_inr(payroll.net_salary)}</b>",
                   ParagraphStyle("nv", parent=normal, textColor=colors.white, fontSize=12, alignment=TA_RIGHT))],
        [Paragraph(f"<i>{amount_in_words(payroll.net_salary)}</i>", normal), ""],
    ], colWidths=[width * 0.6, width * 0.4])
    net.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY), ("SPAN", (0, 1), (1, 1)),
        ("BOX", (0, 0), (-1, -1), 0.8, NAVY),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story += [net, Spacer(1, 8)]
    story.append(Paragraph("Net pay = Basic salary + Allowances + Bonus - Deductions.", small))
    if payroll.is_prorated:
        story.append(Paragraph(
            f"Monthly amounts are pro-rated for {payroll.employed_days} of {payroll.working_days} working days "
            "(joined or left during the month).", small))
    if payroll.remarks:
        story.append(Paragraph(f"Remarks: {payroll.remarks}", small))
    if payroll.paid_on:
        story.append(Paragraph(f"Paid on {payroll.paid_on:%d %b %Y}.", small))
    story += [Spacer(1, 14), Paragraph(
        "This is a computer-generated payslip and does not need a signature. "
        "Please contact HR if any detail is incorrect.", small)]

    doc.build(story)
    return buffer.getvalue()
