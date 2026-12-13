import os
import tempfile
from textwrap import wrap
from dataclasses import dataclass
from typing import Optional

import pyodbc

from backend.models.detail import NamedItem
from backend.models.sale import Sale
from backend.repositories.sale_repository import SaleRepository
from backend.services.settings_service import SettingsService

WIDTH = 40


@dataclass
class Receipt:
    """Everything a printed receipt needs."""

    store_name: str
    address: str
    phone: str
    currency: str
    sale: Sale
    items: list[NamedItem]


def money(receipt: Receipt, amount) -> str:
    return f"{receipt.currency}{amount:,.2f}"


def pair(left: str, right: str) -> str:
    """Left text and right text on one line, 40 characters wide."""
    space = WIDTH - len(left) - len(right)
    if space < 1:
        left = left[:WIDTH - len(right) - 1]
        space = 1
    return left + " " * space + right


def item_lines(receipt: Receipt, named: NamedItem) -> list[str]:
    item = named.item
    lines = wrap(named.medicine_name, WIDTH, break_on_hyphens=False)
    detail = f"  {item.total_base_quantity} x {money(receipt, item.price_per_unit)}"
    if item.total_base_quantity * item.price_per_unit != item.line_total:
        detail = f"  {item.total_base_quantity} units (pack price)"
    amount = money(receipt, item.line_total)
    if len(detail) + 1 + len(amount) > WIDTH:
        lines.extend([detail, amount.rjust(WIDTH)])
    else:
        lines.append(pair(detail, amount))
    return lines


class ReceiptService:
    """Builds a receipt for a sale and turns it into text, a PDF file, or a print job."""

    def __init__(
        self,
        connection: pyodbc.Connection,
        sale_repository: Optional[SaleRepository] = None,
        settings_service: Optional[SettingsService] = None,
    ):
        self.sale_repository = sale_repository or SaleRepository(connection)
        self.settings_service = settings_service or SettingsService()

    def build(self, sale_id: int) -> Receipt:
        sale = self.sale_repository.get_by_id(sale_id)
        if sale is None:
            raise ValueError("Sale not found.")
        items = self.sale_repository.get_named_items(sale_id)
        settings = self.settings_service.load()
        return Receipt(
            store_name=settings.pharmacy_name,
            address=settings.address,
            phone=settings.phone,
            currency=settings.currency_symbol,
            sale=sale,
            items=items,
        )

    def to_text(self, receipt: Receipt) -> str:
        """The receipt as plain text, 40 characters wide."""
        sale = receipt.sale
        lines = []
        for text in (receipt.store_name, receipt.address, receipt.phone):
            if text:
                lines.extend(part.center(WIDTH).rstrip() for part in wrap(text, WIDTH, break_on_hyphens=False))
        lines.append("-" * WIDTH)
        lines.append(pair(f"Sale #{sale.sale_id}", sale.sale_date.strftime("%Y-%m-%d %H:%M")))
        lines.append("-" * WIDTH)
        for named in receipt.items:
            lines.extend(item_lines(receipt, named))
        lines.append("-" * WIDTH)
        lines.append(pair("Subtotal", money(receipt, sale.subtotal)))
        lines.append(pair("Discount", money(receipt, sale.discount)))
        lines.append(pair("Tax", money(receipt, sale.tax_amount)))
        lines.append(pair("TOTAL", money(receipt, sale.total_amount)))
        lines.append(pair("Payment", sale.payment_method))
        lines.append("-" * WIDTH)
        lines.append("Thank you!".center(WIDTH).rstrip())
        return "\n".join(lines)

    def to_pdf(self, receipt: Receipt, path: str) -> None:
        """Write the receipt as a narrow (80 mm) PDF."""
        from reportlab.pdfgen import canvas

        lines = self.to_text(receipt).split("\n")
        line_height = 11
        page_width = 226
        page_height = line_height * len(lines) + 30
        pdf = canvas.Canvas(path, pagesize=(page_width, page_height))
        pdf.setTitle(f"Receipt - Sale #{receipt.sale.sale_id}")
        pdf.setFont("Courier", 8)
        y = page_height - 20
        for line in lines:
            if line.startswith("TOTAL "):
                pdf.setFont("Courier-Bold", 8)
            pdf.drawString(16, y, line)
            if line.startswith("TOTAL "):
                pdf.setFont("Courier", 8)
            y = y - line_height
        pdf.save()

    def print_receipt(self, receipt: Receipt) -> str:
        """Write the PDF to a temp file and send it to the Windows printer. Returns the file path."""
        if not hasattr(os, "startfile"):
            raise OSError("Printing is only supported on Windows.")
        handle, path = tempfile.mkstemp(suffix=".pdf", prefix="receipt_")
        os.close(handle)
        self.to_pdf(receipt, path)
        os.startfile(path, "print")
        return path
