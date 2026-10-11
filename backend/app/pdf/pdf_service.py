"""
Invoice PDF generator.

Produces two layouts from the same `Invoice` / `CompanyDetails` models:

- `generate_job_work_invoice_pdf`  -> compact DC-wise job-work invoice
- `generate_invoice_pdf`           -> standard tax invoice (routes to the
                                      job-work layout automatically when
                                      `invoice.invoice_type == "job_work"`)

Both layouts share the same brand palette, currency formatting, and
page-numbering footer so the output is consistent regardless of which
template is used.
"""

from __future__ import annotations

import base64
import binascii
import io
from collections import defaultdict

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.fonts import addMapping
import os

font_dir = os.path.join(os.path.dirname(__file__), "..", "assets", "fonts")
pdfmetrics.registerFont(TTFont('Roboto', os.path.join(font_dir, 'Roboto-Regular.ttf')))
pdfmetrics.registerFont(TTFont('Roboto-Bold', os.path.join(font_dir, 'Roboto-Bold.ttf')))
addMapping('Roboto', 1, 0, 'Roboto-Bold')

from app.models import models

# --------------------------------------------------------------------------
# Brand palette - shared across both invoice layouts for a consistent look
# --------------------------------------------------------------------------
NAVY = colors.HexColor("#1A365D")
ACCENT_BLUE = colors.HexColor("#2B6CB0")
SLATE = colors.HexColor("#4A5568")
BORDER_GREY = colors.HexColor("#CBD5E0")
LIGHT_BLUE_BG = colors.HexColor("#EAF4FC")
ZEBRA_ROW = colors.HexColor("#F7FAFC")
WHITE = colors.white

LOGO_MAX_WIDTH = 70
LOGO_MAX_HEIGHT = 55


# --------------------------------------------------------------------------
# Currency / number formatting
#
# ReportLab's built-in Helvetica font does not include the Unicode rupee
# glyph (Rs symbol). Rendering it directly produces a solid black box on
# the PDF, so amounts are shown as "Rs. 1,23,456.00" using the Indian
# digit-grouping convention instead.
# --------------------------------------------------------------------------
def format_amount(value) -> str:
    """Format a number with Indian-style digit grouping, e.g. 1,23,456.00."""
    try:
        value = float(value or 0)
    except (TypeError, ValueError):
        value = 0.0

    negative = value < 0
    whole, _, frac = f"{abs(value):.2f}".partition(".")

    if len(whole) > 3:
        last_three = whole[-3:]
        remainder = whole[:-3]
        groups = []
        while len(remainder) > 2:
            groups.insert(0, remainder[-2:])
            remainder = remainder[:-2]
        if remainder:
            groups.insert(0, remainder)
        whole = ",".join(groups + [last_three])

    formatted = f"{whole}.{frac}"
    return f"-{formatted}" if negative else formatted


def money(value) -> str:
    """Currency-labelled, comma-grouped amount safe for ReportLab base fonts."""
    return f"₹{format_amount(value)}"


def qty(value, decimals: int = 2) -> str:
    """Format a plain (non-currency) quantity, tolerating None."""
    try:
        return f"{float(value or 0):.{decimals}f}"
    except (TypeError, ValueError):
        return "-"


def text_or_dash(value) -> str:
    return str(value) if value not in (None, "") else "-"


def tax_breakup_rows(invoice: models.Invoice) -> list[tuple[str, float]]:
    """Return GST labels and amounts grouped by product rate and taxable value."""
    taxable_by_rate = defaultdict(float)
    for item in invoice.items or []:
        rate = float(getattr(item.product, "gst_percentage", 0) or 0)
        taxable_by_rate[rate] += float(item.amount or 0)

    is_interstate = bool(invoice.igst)
    rows = []
    for gst_rate, taxable_value in sorted(taxable_by_rate.items()):
        if not gst_rate:
            continue
        if is_interstate:
            rows.append((f"IGST {gst_rate:g}% on {format_amount(taxable_value)}", taxable_value * gst_rate / 100))
        else:
            half_rate = gst_rate / 2
            tax_amount = taxable_value * half_rate / 100
            rows.extend([
                (f"CGST {half_rate:g}% on {format_amount(taxable_value)}", tax_amount),
                (f"SGST {half_rate:g}% on {format_amount(taxable_value)}", tax_amount),
            ])

    # Preserve a useful breakdown for older invoices whose item/product data is incomplete.
    if not rows:
        if is_interstate:
            rows.append(("IGST", invoice.igst))
        else:
            rows.extend([
                ("CGST", invoice.cgst),
                ("SGST", invoice.sgst),
            ])
    return rows


# --------------------------------------------------------------------------
# Shared helpers
# --------------------------------------------------------------------------
def get_company_logo(logo: str | None):
    """Return a scaled logo flowable, or None when no valid image was saved."""
    if not logo:
        return None

    try:
        image_data = logo.split(",", 1)[1] if logo.startswith("data:image/") else logo
        image_stream = io.BytesIO(base64.b64decode(image_data, validate=True))
        width, height = ImageReader(image_stream).getSize()
        if width <= 0 or height <= 0:
            return None

        scale = min(LOGO_MAX_WIDTH / width, LOGO_MAX_HEIGHT / height)
        image_stream.seek(0)
        return Image(image_stream, width=width * scale, height=height * scale)
    except (ValueError, binascii.Error, OSError):
        return None


class _NumberedCanvas(pdf_canvas.Canvas):
    """Canvas that stamps a 'Page X of Y' footer once the full page count
    is known, so multi-page invoices (long item lists) paginate cleanly."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict] = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_page_number(total_pages)
            super().showPage()
        super().save()

    def _draw_page_number(self, total_pages: int):
        if total_pages <= 1:
            return  # keep single-page invoices free of clutter
        self.setFont("Roboto", 7.5)
        self.setFillColor(SLATE)
        page_width = self._pagesize[0]
        self.drawRightString(
            page_width - 22, 12, f"Page {self._pageNumber} of {total_pages}"
        )


def _build_shared_styles() -> dict[str, ParagraphStyle]:
    """Central style sheet reused by both invoice layouts to avoid drift
    between the two templates."""
    base = getSampleStyleSheet()
    styles = {
        "tiny": ParagraphStyle(
            "Tiny", parent=base["Normal"], fontName="Roboto", fontSize=6.6, leading=8.4
        ),
    }
    styles["small"] = ParagraphStyle(
        "Small", parent=styles["tiny"], fontSize=7.5, leading=9.5
    )
    styles["bold_small"] = ParagraphStyle(
        "BoldSmall", parent=styles["small"], fontName="Roboto-Bold"
    )
    styles["bold_centre"] = ParagraphStyle(
        "BoldCentre", parent=styles["bold_small"], alignment=1
    )
    styles["centre"] = ParagraphStyle(
        "Centre", parent=styles["small"], alignment=1
    )
    styles["right"] = ParagraphStyle(
        "Right", parent=styles["small"], alignment=2
    )
    styles["body"] = ParagraphStyle(
        "Body", parent=base["Normal"], fontName="Roboto", fontSize=9,
        leading=12, textColor=SLATE,
    )
    styles["body_bold"] = ParagraphStyle(
        "BodyBold", parent=styles["body"], fontName="Roboto-Bold", textColor=colors.black,
    )
    styles["subtitle"] = ParagraphStyle(
        "Subtitle", parent=base["Normal"], fontName="Roboto-Bold",
        fontSize=12, leading=16, textColor=NAVY,
    )
    styles["title"] = ParagraphStyle(
        "Title", parent=base["Normal"], fontName="Roboto-Bold",
        fontSize=20, leading=24, textColor=NAVY,
    )
    styles["table_header"] = ParagraphStyle(
        "TableHeader", parent=base["Normal"], fontName="Roboto-Bold",
        fontSize=8, leading=10, textColor=WHITE, alignment=1,
    )
    styles["cell"] = ParagraphStyle(
        "Cell", parent=base["Normal"], fontName="Roboto", fontSize=8.5, leading=11,
    )
    styles["cell_centre"] = ParagraphStyle(
        "CellCentre", parent=styles["cell"], alignment=1
    )
    styles["cell_right"] = ParagraphStyle(
        "CellRight", parent=styles["cell"], alignment=2
    )
    return styles


# ==========================================================================
# Job-work invoice (compact, DC-wise layout)
# ==========================================================================
def generate_job_work_invoice_pdf(invoice: models.Invoice, company: models.CompanyDetails) -> io.BytesIO:
    """Render the compact DC-wise job-work invoice layout used by textile units."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=22, rightMargin=22, topMargin=18, bottomMargin=24,
        title=f"Job Work Invoice {getattr(invoice, 'invoice_number', '')}".strip(),
    )
    s = _build_shared_styles()
    job_line = colors.HexColor("#8CC4EB")
    job_fill = colors.HexColor("#EAF6FF")
    job_soft_fill = colors.HexColor("#F7FBFF")
    job_text = colors.HexColor("#1C527D")

    company_name = company.company_name if company else "Your Company Name"
    logo = get_company_logo(company.logo if company else None)

    # --- Header: logo + company block, plus invoice number/date box -------
    company_block = [
        Paragraph(f"<b>{company_name.upper()}</b>",
                  ParagraphStyle("JobCompany", parent=s["bold_small"], fontSize=18, leading=21,
                                 textColor=job_text, alignment=1)),
        Paragraph(text_or_dash(company and company.address) if company else "", ParagraphStyle("JobAddress", parent=s["centre"], fontSize=9.5, leading=12)),
        Paragraph(f"GST: {text_or_dash(company and company.gst) if company else '-'}", s["centre"]),
    ]
    header_left = (
        Table([[logo, company_block]], colWidths=[80, 305], style=[
            ("VALIGN", (0, 0), (0, 0), "MIDDLE"), ("VALIGN", (1, 0), (1, 0), "MIDDLE"),
            ("ALIGN", (0, 0), (0, 0), "CENTER"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ])
        if logo else company_block
    )

    invoice_box = [
        [Paragraph("<b>JOB WORK INVOICE</b>",
                   ParagraphStyle("JobTitle", parent=s["centre"], fontSize=12, textColor=job_text)), ""],
        [Paragraph("<b>INVOICE NO.</b>", ParagraphStyle("JobNoLabel", parent=s["bold_small"], fontSize=7.5, textColor=job_text)), Paragraph(text_or_dash(invoice.invoice_number), ParagraphStyle("JobNoValue", parent=s["right"], fontSize=8.5, fontName="Helvetica-Bold"))],
        [Paragraph("<b>INVOICE DATE</b>", ParagraphStyle("JobDateLabel", parent=s["bold_small"], fontSize=7.5, textColor=job_text)),
         Paragraph(invoice.invoice_date.strftime("%d/%m/%Y") if invoice.invoice_date else "-", ParagraphStyle("JobDateValue", parent=s["right"], fontSize=8.5, fontName="Helvetica-Bold"))],
    ]
    invoice_table = Table(invoice_box, colWidths=[48, 104])
    invoice_table.setStyle(TableStyle([
        ("SPAN", (0, 0), (1, 0)), ("BACKGROUND", (0, 0), (1, 0), job_fill),
        ("GRID", (0, 0), (-1, -1), 0.5, job_line), ("BACKGROUND", (0, 1), (0, -1), job_soft_fill),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    header = Table([[header_left, invoice_table]], colWidths=[385, 152])
    header.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, job_line), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBEFORE", (1, 0), (1, -1), 0.8, job_line), ("BACKGROUND", (0, 0), (0, 0), job_soft_fill),
        # The nested cells already control their own spacing. Zero outer padding
        # keeps the invoice number/date panel exactly inside the 537pt document grid.
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))

    # --- Customer + job details --------------------------------------------
    customer = invoice.customer
    customer_lines = [
        Paragraph("<b>To M/S</b>", ParagraphStyle("BillTo", parent=s["bold_small"], fontSize=8, textColor=job_text)),
        Paragraph(f"<b>{customer.company_name}</b>", ParagraphStyle("CustomerName", parent=s["bold_small"], fontSize=11, leading=13, textColor=job_text)),
        Paragraph(text_or_dash(customer.address) if customer.address else "", ParagraphStyle("CustomerAddress", parent=s["tiny"], fontSize=8.5, leading=10.5)),
        Paragraph(f"<b>GSTIN:</b> {text_or_dash(customer.gst_number)}", ParagraphStyle("CustomerGst", parent=s["tiny"], fontSize=8.2)),
    ]
    # Keep the three job-detail fields visually distinct without adding lines
    # through the "Bill To" panel on the left.
    job_details = Table([
        [Paragraph(f"<b>Party DC No:</b> {text_or_dash(invoice.challan_number)}", s["small"])],
        [Paragraph(f"<b>Job Work Ref. No.:</b> {text_or_dash(invoice.job_work_reference)}", s["small"])],
        [Paragraph(f"<b>Vehicle No:</b> {text_or_dash(invoice.transport)}", s["small"])],
        [Paragraph(f"<b>Work:</b> {text_or_dash(invoice.job_work_description)}", s["small"])],
    ], colWidths=[182])
    job_details.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (0, 2), 0.5, job_line),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    details = Table([[customer_lines, job_details]], colWidths=[355, 182])
    details.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.7, job_line), ("LINEBEFORE", (1, 0), (1, -1), 0.5, job_line),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        # Let the nested job-details table reach the full width of its panel,
        # while retaining the existing padding in the customer panel.
        ("LEFTPADDING", (1, 0), (1, 0), 0), ("RIGHTPADDING", (1, 0), (1, 0), 0),
        ("TOPPADDING", (1, 0), (1, 0), 0), ("BOTTOMPADDING", (1, 0), (1, 0), 0),
        ("BACKGROUND", (0, 0), (-1, -1), job_soft_fill),
    ]))

    # --- Items table ---------------------------------------------------------
    headings = ["S.No", "DC No.", "DC Date", "Fabric Description", "HSN/SAC", "Count", "Dia", "GG", "LL", "Rolls", "Weight (Kg)", "Rate (₹/Kg)", "Amount"]
    rows = [[Paragraph(f"{h}", s["bold_centre"]) for h in headings]]

    items = list(invoice.items) if invoice.items else []
    for number, item in enumerate(items, 1):
        product = item.product
        prod_desc = f"{product.product_name} ({product.color})" if product.color else product.product_name
        rows.append([
            Paragraph(str(number), s["centre"]),
            Paragraph(text_or_dash(item.dc_number), s["centre"]),
            Paragraph(item.dc_date.strftime("%d/%m/%y") if item.dc_date else "-", s["centre"]),
            Paragraph(prod_desc, s["tiny"]),
            Paragraph(text_or_dash(product.hsn), s["centre"]),
            Paragraph(text_or_dash(getattr(item, "yarn_count", None) or product.yarn_count), s["centre"]),
            Paragraph(f"{item.dia}\"" if item.dia else "-", s["centre"]),
            Paragraph(f"<b>{text_or_dash(getattr(item, 'gauge', None) or product.gauge)}</b>", s["centre"]),
            Paragraph(text_or_dash(getattr(item, "loop_length", None) or getattr(product, "loop_length", None)), s["centre"]),
            Paragraph(f"{item.rolls:g}" if item.rolls is not None else "-", s["right"]),
            Paragraph(format_amount(item.quantity), s["right"]),
            Paragraph(format_amount(item.rate), s["right"]),
            Paragraph(f"₹{format_amount(item.amount)}", s["right"]),
        ])
    if not items:
        rows.append([Paragraph("No items added to this invoice.", s["centre"])])

    total_rolls = sum((item.rolls or 0) for item in items)
    total_weight = sum((item.quantity or 0) for item in items)
    
    rows.append(
        [Paragraph("", s["tiny"])] * 8
        + [Paragraph("<b>TOTAL:</b>", s["bold_small"] if "bold_small" in s else s["right"]),
           Paragraph(f"<b>{total_rolls:g}</b>" if total_rolls else "-", s["right"]),
           Paragraph(f"<b>{format_amount(total_weight)}</b>" if total_weight else "-", s["right"]),
           Paragraph("", s["right"]),
           Paragraph(f"<b>{money(invoice.subtotal)}</b>", s["right"])]
    )

    item_table = Table(rows, colWidths=[20, 28, 45, 105, 42, 36, 25, 25, 32, 30, 45, 45, 59], repeatRows=1)
    zebra = [("BACKGROUND", (0, r), (-1, r), ZEBRA_ROW) for r in range(1, len(rows) - 1) if r % 2 == 0]
    item_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), job_fill), ("TEXTCOLOR", (0, 0), (-1, 0), job_text),
        ("GRID", (0, 0), (-1, -1), 0.35, job_line), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("BACKGROUND", (0, -1), (-1, -1), job_soft_fill),
        *zebra,
    ]))
    if not items:
        item_table.setStyle(TableStyle([("SPAN", (0, 1), (-1, 1))]))

    # --- Tax + grand total --------------------------------------------------
    tax_rows = [
        [Paragraph(label, s["bold_small"]), Paragraph(money(amount), s["right"])]
        for label, amount in tax_breakup_rows(invoice)
    ]
    tax_rows.append([
        Paragraph("Round Off", s["bold_small"]),
        Paragraph(money(getattr(invoice, "round_off", 0.0)), s["right"]),
    ])
    tax_rows.append([
        Paragraph("<b>GRAND TOTAL</b>", ParagraphStyle("GrandLabel", parent=s["bold_small"], fontSize=10, textColor=NAVY)),
        Paragraph(f"<b>{money(invoice.grand_total)}</b>", ParagraphStyle("GrandValue", parent=s["right"], fontSize=10)),
    ])
    taxes = Table(tax_rows, colWidths=[130, 100], hAlign="RIGHT")
    taxes.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, job_line),
        ("BACKGROUND", (0, -1), (-1, -1), job_fill),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))

    bank_name = company.bank_name if company else "-"
    ac_no = company.account_number if company else "-"
    ifsc = company.ifsc if company else "-"
    branch = company.branch if hasattr(company, "branch") and company.branch else "-"

    bank_rows = [
        [Paragraph("<b>Bank Transfer Information</b>", s["bold_small"]), ""],
        [Paragraph("Bank Name", s["bold_small"]), Paragraph(text_or_dash(bank_name), s["small"])],
        [Paragraph("A/c Number", s["bold_small"]), Paragraph(text_or_dash(ac_no), s["small"])],
        [Paragraph("Branch & IFSC", s["bold_small"]), Paragraph(f"{text_or_dash(branch)} / {text_or_dash(ifsc)}", s["small"])],
    ]
    bank_table = Table(bank_rows, colWidths=[90, 207])
    bank_table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, job_line),
        ("SPAN", (0, 0), (1, 0)),
        ("BACKGROUND", (0, 0), (-1, 0), job_fill),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))

    taxes_and_bank = Table([[bank_table, taxes]], colWidths=[307, 230])
    taxes_and_bank.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))

    default_declaration = "<b>Declaration:</b> We certify that the above knitting job work has been completed as per the customer's instructions and the particulars are true and correct."
    declaration_text = company.declaration.strip() if company and getattr(company, "declaration", None) else default_declaration
    # Allow the user to disable declaration by putting a space or we just wrap it in <b> if it doesn't have it
    if declaration_text and not declaration_text.startswith("<b>"):
        declaration_text = f"<b>Declaration:</b> {declaration_text}"

    footer = Table([[
        [
            Paragraph(f"<b>Rupees:</b> {text_or_dash(invoice.amount_words)}", s["small"]),
            Spacer(1, 15),
            Paragraph(declaration_text, s["tiny"])
        ],
        Paragraph(
            f"For <b>{company_name}</b><br/><br/><br/>Authorized Signatory",
            ParagraphStyle("Signature", parent=s["small"], alignment=1),
        ),
    ]], colWidths=[350, 187])
    footer.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.7, job_line), ("LINEBEFORE", (1, 0), (1, -1), 0.5, job_line),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("BACKGROUND", (0, 0), (-1, -1), job_soft_fill),
    ]))

    story = [
        header, Spacer(1, 4), details, Spacer(1, 4), item_table, Spacer(1, 4),
        taxes_and_bank, Spacer(1, 4),
        KeepTogether([footer, Spacer(1, 3), Paragraph("", s["tiny"])]),
    ]
    doc.build(story, canvasmaker=_NumberedCanvas)
    buffer.seek(0)
    return buffer


# ==========================================================================
# Standard tax invoice
# ==========================================================================
def generate_invoice_pdf(invoice: models.Invoice, company: models.CompanyDetails) -> io.BytesIO:
    if invoice.invoice_type == "job_work":
        return generate_job_work_invoice_pdf(invoice, company)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=40,
        title=f"Tax Invoice {getattr(invoice, 'invoice_number', '')}".strip(),
    )
    story: list = []
    s = _build_shared_styles()

    is_job_work = invoice.invoice_type == "job_work"
    document_title = "JOB WORK INVOICE" if is_job_work else "TAX INVOICE"

    # --- 1. Header: company block + invoice title/number -------------------
    company_name = company.company_name if company else "Your Textile Company"
    company_address = company.address if company else "123, Textile Market, Ring Road, Surat"
    company_gst = company.gst if company else "-"
    company_pan = company.pan if company else "-"

    company_info = [
        Paragraph(company_name, s["title"]),
        Spacer(1, 4),
        Paragraph(f"<b>Address:</b> {text_or_dash(company_address)}", s["body"]),
        Paragraph(f"<b>GSTIN:</b> {text_or_dash(company_gst)} | <b>PAN:</b> {text_or_dash(company_pan)}", s["body"]),
    ]

    logo = get_company_logo(company.logo if company else None)
    header_left = (
        Table([[logo, company_info]], colWidths=[80, 240], style=[
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ])
        if logo else company_info
    )

    header_right = [
        Paragraph(document_title, ParagraphStyle(
            "DocTitle", parent=s["title"], alignment=2,
            fontSize=18 if is_job_work else 22, textColor=ACCENT_BLUE,
        )),
        Spacer(1, 6),
        Paragraph(f"<b>Invoice No:</b> {text_or_dash(invoice.invoice_number)}",
                  ParagraphStyle("RightBold", parent=s["body_bold"], alignment=2)),
        Paragraph(f"<b>Date:</b> {invoice.invoice_date.strftime('%d-%b-%Y') if invoice.invoice_date else '-'}",
                  ParagraphStyle("RightText", parent=s["body"], alignment=2)),
    ]

    header_table = Table([[header_left, header_right]], colWidths=[320, 220])
    header_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(header_table)
    story.append(Spacer(1, 6))
    story.append(_hr())
    story.append(Spacer(1, 12))

    # --- 2. Customer + shipping / job details -------------------------------
    cust = invoice.customer
    customer_info = [
        Paragraph("<b>Billed To:</b>", s["subtitle"]),
        Spacer(1, 4),
        Paragraph(f"<b>{cust.company_name}</b>", s["body_bold"]),
        Paragraph(f"Contact: {text_or_dash(cust.contact_person)}", s["body"]),
        Paragraph(f"Address: {text_or_dash(cust.address)}", s["body"]),
        Paragraph(f"GSTIN: {text_or_dash(cust.gst_number)} | PAN: {text_or_dash(cust.pan_number)}", s["body"]),
        Paragraph(f"Mobile: {text_or_dash(cust.mobile)}", s["body"]),
    ]

    if is_job_work:
        meta_heading = "Job Work Details:"
        meta_line_1 = f"<b>Job Reference:</b> {text_or_dash(invoice.job_work_reference)}"
        meta_line_2 = f"<b>Challan No:</b> {text_or_dash(invoice.challan_number)}"
        meta_line_3 = f"<b>Work Description:</b> {text_or_dash(invoice.job_work_description)}"
    else:
        meta_heading = "Shipping / Dispatch Details:"
        meta_line_1 = f"<b>Shipping Address:</b> {text_or_dash(cust.shipping_address or cust.address)}"
        meta_line_2 = f"<b>Transport:</b> {text_or_dash(invoice.transport)}"
        meta_line_3 = f"<b>Sale Order:</b> {text_or_dash(invoice.sale_order)}"

    invoice_meta = [
        Paragraph(f"<b>{meta_heading}</b>", s["subtitle"]),
        Spacer(1, 4),
        Paragraph(meta_line_1, s["body"]),
        Spacer(1, 4),
        Paragraph(meta_line_2, s["body"]),
        Paragraph(meta_line_3, s["body"]),
        Paragraph(f"<b>Payment Terms:</b> {text_or_dash(invoice.payment_terms)}", s["body"]),
    ]

    details_table = Table([[customer_info, invoice_meta]], colWidths=[270, 270])
    details_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(details_table)
    story.append(Spacer(1, 15))

    # --- 3. Items table ------------------------------------------------------
    headings = ["S.No", "Product", "HSN / SAC", "Color", "Qty", "Unit", "Rate", "GST %", "Amount"]
    items_data = [[Paragraph(h, s["table_header"]) for h in headings]]

    items = list(invoice.items) if invoice.items else []
    for idx, item in enumerate(items, 1):
        prod = item.product
        items_data.append([
            Paragraph(str(idx), s["cell_centre"]),
            Paragraph(prod.product_name, s["cell"]),
            Paragraph(text_or_dash(prod.hsn), s["cell_centre"]),
            Paragraph(text_or_dash(prod.color), s["cell_centre"]),
            Paragraph(qty(item.quantity), s["cell_right"]),
            Paragraph(text_or_dash(prod.unit) if prod.unit else "Mtrs", s["cell_centre"]),
            Paragraph(money(item.rate), s["cell_right"]),
            Paragraph(f"{prod.gst_percentage:.1f}%", s["cell_centre"]),
            Paragraph(money(item.amount), s["cell_right"]),
        ])
    if not items:
        items_data.append([Paragraph("No items added to this invoice.", s["cell_centre"])])

    items_table = Table(items_data, colWidths=[30, 140, 50, 50, 45, 45, 55, 45, 80], repeatRows=1)
    zebra = [("BACKGROUND", (0, r), (-1, r), ZEBRA_ROW) for r in range(1, len(items_data)) if r % 2 == 0]
    items_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ALIGN", (0, 0), (-1, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GREY),
        *zebra,
    ]))
    if not items:
        items_table.setStyle(TableStyle([("SPAN", (0, 1), (-1, 1))]))
    story.append(items_table)
    story.append(Spacer(1, 10))

    # --- 4. Bank details + totals --------------------------------------------
    bank_name = company.bank_name if company else "-"
    ac_no = company.account_number if company else "-"
    ifsc = company.ifsc if company else "-"
    branch = company.branch if hasattr(company, "branch") and company.branch else "-"

    bank_details = [
        Paragraph("<b>Bank Transfer Information</b>", s["subtitle"]),
        Spacer(1, 4),
        Paragraph(f"<b>Bank Name:</b> {text_or_dash(bank_name)}", s["body"]),
        Paragraph(f"<b>Branch:</b> {text_or_dash(branch)}", s["body"]),
        Paragraph(f"<b>A/c Number:</b> {text_or_dash(ac_no)}", s["body"]),
        Paragraph(f"<b>IFSC Code:</b> {text_or_dash(ifsc)}", s["body"]),
        Spacer(1, 8),
        Paragraph(f"<b>Remarks:</b> {text_or_dash(invoice.remarks) if invoice.remarks else 'Thank you for your business!'}", s["body"]),
    ]

    totals_rows = [[Paragraph("<b>Subtotal:</b>", s["body"]), Paragraph(money(invoice.subtotal), s["cell_right"])]]
    for label, amount in tax_breakup_rows(invoice):
        totals_rows.append([Paragraph(f"<b>{label}:</b>", s["body"]), Paragraph(money(amount), s["cell_right"])])
    totals_rows.append([
        Paragraph("<b>Round Off:</b>", s["body"]),
        Paragraph(money(getattr(invoice, "round_off", 0.0)), s["cell_right"]),
    ])
    totals_rows.append([
        Paragraph("<b>Grand Total:</b>", ParagraphStyle("GrandBold", parent=s["body_bold"], fontSize=11, textColor=NAVY)),
        Paragraph(f"<b>{money(invoice.grand_total)}</b>",
                  ParagraphStyle("GrandRight", parent=s["cell_right"], fontSize=11, fontName="Helvetica-Bold")),
    ])
    totals_table = Table(totals_rows, colWidths=[110, 110])
    totals_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_GREY),
        ("BACKGROUND", (0, -1), (-1, -1), LIGHT_BLUE_BG),
    ]))

    financials_table = Table([[bank_details, totals_table]], colWidths=[320, 220])
    financials_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(financials_table)

    # --- 5. Amount in words + signature block (kept together) ---------------
    sig_left = [
        Paragraph("<b>Terms & Conditions:</b>", s["body_bold"]),
        Paragraph("1. Goods once sold will not be taken back.", s["body"]),
        Paragraph("2. Subject to Surat jurisdiction.", s["body"]),
    ]
    sig_right = [
        Paragraph(f"For <b>{company_name}</b>", ParagraphStyle("CenterBold", parent=s["body_bold"], alignment=1)),
        Spacer(1, 40),
        Paragraph("Authorized Signatory", ParagraphStyle("CenterText", parent=s["body"], alignment=1)),
    ]
    sig_table = Table([[sig_left, sig_right]], colWidths=[300, 240])
    sig_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))

    signature_section = [
        Spacer(1, 10),
        Paragraph(f"<b>Amount in Words:</b> <i>{text_or_dash(invoice.amount_words)}</i>", s["body"]),
        Spacer(1, 20),
        sig_table,
    ]
    story.append(KeepTogether(signature_section))

    doc.build(story, canvasmaker=_NumberedCanvas)
    buffer.seek(0)
    return buffer


def _hr(width: float = 540, color=BORDER_GREY, thickness: float = 0.75):
    """A thin horizontal rule used to separate the header from the body."""
    line = Table([[""]], colWidths=[width], rowHeights=[thickness])
    line.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), color)]))
    return line


def generate_quotation_pdf(quotation: models.Quotation, company: models.CompanyDetails) -> io.BytesIO:
    """Generate high-precision PDF for a Quotation using ReportLab matching Invoice_app design."""
    from reportlab.platypus import HRFlowable
    
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=28,
        rightMargin=28,
        topMargin=22,
        bottomMargin=22
    )
    styles = getSampleStyleSheet()
    normal = styles['Normal']

    TEAL_PRIMARY = colors.HexColor('#0F3846')
    TEAL_BANNER = colors.HexColor('#0E4B56')
    BADGE_BG = colors.HexColor('#D9EBF1')
    BADGE_BORDER = colors.HexColor('#B0D3DE')
    CARD_BG = colors.HexColor('#F7FAFC')
    CARD_BORDER = colors.HexColor('#D5E2E6')
    TEXT_DARK = colors.HexColor('#1A202C')
    TEXT_MUTED = colors.HexColor('#4A5568')

    title_s = ParagraphStyle('CompTitle', parent=normal, fontName='Roboto-Bold', fontSize=22, leading=24, textColor=TEAL_PRIMARY, alignment=2)
    tag_s = ParagraphStyle('CompTag', parent=normal, fontName='Roboto', fontSize=10, leading=12, textColor=TEAL_BANNER, alignment=2)
    meta_s = ParagraphStyle('MetaRight', parent=normal, fontName='Roboto', fontSize=8, leading=11, textColor=TEXT_DARK, alignment=2)
    badge_s = ParagraphStyle('BadgeStyle', parent=normal, fontName='Roboto-Bold', fontSize=8, leading=10, textColor=TEAL_PRIMARY, alignment=1)

    ban_l = ParagraphStyle('BanL', parent=normal, fontName='Roboto-Bold', fontSize=10.5, leading=12, textColor=colors.white)
    ban_r = ParagraphStyle('BanR', parent=normal, fontName='Roboto', fontSize=8.5, leading=10, textColor=colors.white, alignment=2)

    box_h = ParagraphStyle('BoxH', parent=normal, fontName='Roboto-Bold', fontSize=8.5, leading=10, textColor=TEAL_PRIMARY)
    cust_n = ParagraphStyle('CustName', parent=normal, fontName='Roboto-Bold', fontSize=10, leading=12, textColor=TEXT_DARK)
    cust_s = ParagraphStyle('CustSub', parent=normal, fontName='Roboto', fontSize=8, leading=10.5, textColor=TEXT_MUTED)

    sum_l = ParagraphStyle('SumL', parent=normal, fontName='Roboto', fontSize=8, leading=10, textColor=TEXT_MUTED)
    sum_v = ParagraphStyle('SumV', parent=normal, fontName='Roboto-Bold', fontSize=8, leading=10, textColor=TEXT_DARK)

    th_c = ParagraphStyle('THC', parent=normal, fontName='Roboto-Bold', fontSize=8, leading=9.5, textColor=colors.white, alignment=1)
    th_l = ParagraphStyle('THL', parent=normal, fontName='Roboto-Bold', fontSize=8, leading=9.5, textColor=colors.white, alignment=0)
    th_r = ParagraphStyle('THR', parent=normal, fontName='Roboto-Bold', fontSize=8, leading=9.5, textColor=colors.white, alignment=2)

    it_n = ParagraphStyle('ItmN', parent=normal, fontName='Roboto-Bold', fontSize=9, leading=11, textColor=TEXT_DARK)
    it_d = ParagraphStyle('ItmD', parent=normal, fontName='Roboto', fontSize=7.5, leading=9, textColor=TEXT_MUTED)
    it_c = ParagraphStyle('ItmC', parent=normal, fontName='Roboto', fontSize=8.5, leading=10, textColor=TEXT_DARK, alignment=1)
    it_rate = ParagraphStyle('RateV', parent=normal, fontName='Roboto-Bold', fontSize=10.5, leading=12, textColor=TEAL_PRIMARY, alignment=2)
    it_sub = ParagraphStyle('RateS', parent=normal, fontName='Roboto', fontSize=7, leading=8.5, textColor=TEXT_MUTED, alignment=2)

    term_h = ParagraphStyle('TermH', parent=normal, fontName='Roboto-Bold', fontSize=8.5, leading=10, textColor=TEAL_PRIMARY)
    term_p = ParagraphStyle('TermP', parent=normal, fontName='Roboto', fontSize=7.5, leading=9.5, textColor=TEXT_DARK)

    sig_l = ParagraphStyle('SigL', parent=normal, fontName='Roboto-Bold', fontSize=8.5, leading=10, textColor=TEXT_DARK, alignment=1)
    sig_s = ParagraphStyle('SigS', parent=normal, fontName='Roboto', fontSize=7.5, leading=9, textColor=TEXT_MUTED, alignment=1)
    foot_p = ParagraphStyle('Foot', parent=normal, fontName='Roboto', fontSize=7.5, leading=9, textColor=TEXT_MUTED, alignment=1)

    story = []

    # 1. Header Table
    logo_file = os.path.join(os.path.dirname(__file__), '..', 'assets', 'images', 'logo.png')
    logo_w = Image(logo_file, width=135, height=75) if os.path.exists(logo_file) else Paragraph('<b>L.P. KNITS</b>', title_s)

    badge_cell = Table([[Paragraph('GSTIN: 33AEKPL4447C1ZQ', badge_s)]], colWidths=[140])
    badge_cell.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), BADGE_BG),
        ('BOX', (0, 0), (-1, -1), 0.8, BADGE_BORDER),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))

    comp_info = [
        Paragraph('L.P. KNITS', title_s),
        Paragraph('<i>Knit your Style</i>', tag_s),
        Spacer(1, 3),
        Paragraph('<b>Proprietor:</b> Lakshmanan &nbsp;|&nbsp; <b>Mobile:</b> +91 99943 83677', meta_s),
        Paragraph('S.F.No: 1/372 J, Radha Nagar, Nallathupalayam Main Road,<br/>Roja Nagar North, Tirupur - 641 607, Tamil Nadu, India.', meta_s),
        Paragraph('<b>Email:</b> lakshmanv1974@gmail.com', meta_s),
        Spacer(1, 3),
        Table([['', badge_cell]], colWidths=[245, 145], style=[('ALIGN', (1, 0), (1, 0), 'RIGHT'), ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0), ('TOPPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 0)])
    ]

    ht = Table([[logo_w, comp_info]], colWidths=[150, 390])
    ht.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(ht)
    story.append(Spacer(1, 8))

    # 2. Banner
    quote_no = quotation.quotation_number or 'QT-2026-0001'
    quote_date_str = quotation.quotation_date.strftime('%d-%m-%Y') if quotation.quotation_date else '-'
    ban_table = Table([[Paragraph('KNITTING JOB WORK QUOTATION', ban_l), Paragraph(f'Quote Ref: {quote_no} &nbsp;|&nbsp; Date: {quote_date_str}', ban_r)]], colWidths=[270, 270])
    ban_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), TEAL_BANNER),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(ban_table)
    story.append(Spacer(1, 8))

    # 3. Prepared For & Summary Box
    cust = getattr(quotation, 'customer', None)
    c_name = str(quotation.customer_name or (cust.company_name if cust and getattr(cust, 'company_name', None) else '') or 'Valued Client')
    if not c_name.startswith('M/s.'):
        c_name = f'M/s. {c_name}'
    c_addr = str(quotation.customer_address or (cust.address if cust and getattr(cust, 'address', None) else '') or '')
    c_gst = str(quotation.customer_gst or (cust.gst_number if cust and getattr(cust, 'gst_number', None) else '') or '')
    subject = str(quotation.job_work_description or quotation.remarks or 'Knitting Job Work Rate Quotation')

    left_prep = [
        Paragraph('QUOTATION PREPARED FOR', box_h),
        HRFlowable(width='100%', thickness=0.8, color=CARD_BORDER, spaceBefore=2, spaceAfter=4),
        Paragraph(c_name, cust_n),
        Paragraph(c_addr.replace('\n', '<br/>') if c_addr else 'Tirupur, Tamil Nadu', cust_s),
        Paragraph(f'<b>GSTIN:</b> {c_gst}' if c_gst else '', cust_s),
        Paragraph(f'<b>Subject:</b> {subject}', cust_s)
    ]

    first_item = quotation.items[0] if getattr(quotation, 'items', None) else None
    first_dia = first_item.dia if first_item and getattr(first_item, 'dia', None) else '24"'
    first_gauge = first_item.gauge if first_item and getattr(first_item, 'gauge', None) else '20GG'
    valid_str = quotation.valid_until.strftime('%d-%m-%Y') if getattr(quotation, 'valid_until', None) and quotation.valid_until else '30 Days from date of issue'

    sum_items = [
        [Paragraph('Quotation No:', sum_l), Paragraph(quote_no, sum_v)],
        [Paragraph('Date of Issue:', sum_l), Paragraph(quote_date_str, sum_v)],
        [Paragraph('Validity:', sum_l), Paragraph(valid_str, sum_v)],
        [Paragraph('Machine Type:', sum_l), Paragraph('Circular Knitting Machine', sum_v)],
        [Paragraph('Machine Dia / Gauge:', sum_l), Paragraph(f'{first_dia} Dia / {first_gauge}', sum_v)],
    ]
    st = Table(sum_items, colWidths=[100, 150])
    st.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    right_sum = [
        Paragraph('QUOTATION SUMMARY', box_h),
        HRFlowable(width='100%', thickness=0.8, color=CARD_BORDER, spaceBefore=2, spaceAfter=4),
        st
    ]

    meta_t = Table([[left_prep, right_sum]], colWidths=[262, 262])
    meta_t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), CARD_BG),
        ('BOX', (0, 0), (-1, -1), 0.8, CARD_BORDER),
        ('LINEBEFORE', (1, 0), (1, 0), 0.8, CARD_BORDER),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(meta_t)
    story.append(Spacer(1, 8))

    # 4. Commercial Details Title
    story.append(Paragraph('<b>Commercial Details &amp; Rate Schedule</b>', ParagraphStyle('CD', parent=normal, fontName='Roboto-Bold', fontSize=10, leading=12, textColor=TEXT_DARK)))
    story.append(Spacer(1, 4))

    # 5. Rate Table
    rows = [
        [Paragraph('S.NO', th_c),
         Paragraph('FABRIC QUALITY &amp; SPECIFICATION', th_l),
         Paragraph('DIAMETER', th_c),
         Paragraph('GAUGE', th_c),
         Paragraph('UNIT', th_c),
         Paragraph('KNITTING<br/>RATE', th_r)]
    ]

    for idx, item in enumerate(quotation.items or [], start=1):
        p_name = item.product_name or (item.product.product_name if item.product else '2 Thread French Terry')
        p_desc = item.product.description if item.product and item.product.description else 'Uniform loop formation, high quality defect-free finish'
        dia_v = item.dia or '24"'
        gauge_v = item.gauge or '20 GG'
        unit_v = item.product.unit if item.product and item.product.unit else 'Per Kg'
        rate_v = float(item.rate or 0)

        chip_txt = f'<font color="#0F3846"><b>Dia: {dia_v} &nbsp;|&nbsp; Gauge: {gauge_v} &nbsp;|&nbsp; Loop Knit</b></font>'
        item_cell = [
            Paragraph(p_name, it_n),
            Paragraph(f'<i>{p_desc}</i>', it_d),
            Spacer(1, 2),
            Paragraph(chip_txt, it_d)
        ]
        rate_cell = [
            Paragraph(f'Rs. {rate_v:.2f}', it_rate),
            Paragraph('/ kg (+ GST extra)', it_sub)
        ]
        rows.append([
            Paragraph(f'{idx:02d}', it_c),
            item_cell,
            Paragraph(dia_v, it_c),
            Paragraph(gauge_v, it_c),
            Paragraph(unit_v, it_c),
            rate_cell
        ])

    rate_t = Table(rows, colWidths=[36, 230, 64, 60, 50, 100])
    rate_t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), TEAL_BANNER),
        ('GRID', (0, 0), (-1, -1), 0.8, CARD_BORDER),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(rate_t)
    story.append(Spacer(1, 8))

    # 6. Terms
    terms_txt = [
        '1. <b>Yarn Supply &amp; Waxing:</b> Yarn must be delivered on sound cones with standard paraffin waxing. Process invisible wastage is standard (1.5% to 2.0%) as per Tirupur textile industry norms.',
        '2. <b>Taxes:</b> GST as applicable will be charged extra on the knitting invoice amount.',
        '3. <b>Freight &amp; Delivery:</b> Inward yarn freight to our unit and outward greige fabric transportation from our unit shall be arranged on your account.',
        '4. <b>Payment Terms:</b> Payment within 15 to 30 days from the invoice date, or as mutually agreed.',
        '5. <b>Quality Inspection:</b> Complete roll-to-roll continuous knitting inspection ensuring zero barree, uniform loop pile, and zero needle defect.'
    ]
    terms_box = [Paragraph('STANDARD TERMS &amp; CONDITIONS', term_h), Spacer(1, 2)] + [Paragraph(t, term_p) for t in terms_txt]
    terms_t = Table([[terms_box]], colWidths=[540])
    terms_t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), CARD_BG),
        ('BOX', (0, 0), (-1, -1), 0.8, CARD_BORDER),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(terms_t)
    story.append(Spacer(1, 14))

    # 7. Signatures
    clean_cn = c_name.replace('M/s. ', '')
    sig_t = Table([
        [Paragraph('-----------------------------------------------------------', sig_l), Paragraph('', normal), Paragraph('-----------------------------------------------------------', sig_l)],
        [Paragraph(f'Accepted By ({clean_cn})', sig_l), Paragraph('', normal), Paragraph('For L.P. KNITS', sig_l)],
        [Paragraph('Authorized Signatory &amp; Seal', sig_s), Paragraph('', normal), Paragraph('Lakshmanan (Authorized Signatory)', sig_s)],
    ], colWidths=[235, 70, 235])
    sig_t.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
    ]))
    story.append(sig_t)
    story.append(Spacer(1, 10))

    # 8. Footer Note
    story.append(Paragraph('<i>Thank you for your business inquiry with L.P. KNITS. We assure you of the highest quality standards and timely delivery.</i>', foot_p))

    doc.build(story)
    buffer.seek(0)
    return buffer


