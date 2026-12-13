import os
from datetime import date, datetime
from decimal import Decimal

import pytest

from backend.models.detail import NamedItem
from backend.models.sale import Sale
from backend.models.sale_item import SaleItem
from backend.services.receipt_service import WIDTH, ReceiptService
from backend.services.settings_service import AppSettings
from fakes import FakeConnection


class FakeSaleRepo:
    def __init__(self, sale, items):
        self.sale = sale
        self.items = items

    def get_by_id(self, sale_id):
        return self.sale

    def get_named_items(self, sale_id):
        return self.items


class FakeSettings:
    def load(self):
        return AppSettings("City Pharmacy", "123 Main Street", "0300-1234567")


def make_named(name, units, price, total):
    item = SaleItem(1, 1, 10, 10, units, Decimal("100"), Decimal("10"), Decimal(price),
                    Decimal(total), Decimal("0"), quantity_units=units, sale_item_id=1)
    return NamedItem(item, name, "B1", date(2027, 1, 1))


def make_service(items=None):
    sale = Sale(1, Decimal("30.00"), Decimal("28.50"), "Cash", discount=Decimal("3.00"),
                tax_amount=Decimal("1.50"), sale_id=7, sale_date=datetime(2026, 5, 1, 14, 30))
    if items is None:
        items = [make_named("Panadol", 3, "10.00", "30.00")]
    return ReceiptService(FakeConnection(), FakeSaleRepo(sale, items), FakeSettings())


def test_build_uses_sale_items_and_store_details():
    receipt = make_service().build(7)
    assert receipt.store_name == "City Pharmacy"
    assert receipt.sale.sale_id == 7
    assert receipt.items[0].medicine_name == "Panadol"


def test_build_fails_for_unknown_sale():
    service = make_service()
    service.sale_repository.sale = None
    with pytest.raises(ValueError):
        service.build(99)


def test_text_receipt_is_at_most_40_characters_wide():
    long_name = "A very long medicine name that cannot fit on one receipt line"
    service = make_service([make_named(long_name, 3, "10.00", "30.00")])
    text = service.to_text(service.build(7))
    assert long_name in " ".join(text.split())
    for line in text.split("\n"):
        assert len(line) <= WIDTH


def test_text_receipt_shows_store_items_and_totals():
    service = make_service()
    text = service.to_text(service.build(7))
    assert "City Pharmacy" in text
    assert "Sale #7" in text
    assert "Panadol" in text
    assert "3 x Rs 10.00" in text
    assert "Discount" in text and "Rs 3.00" in text
    assert "TOTAL" in text and "Rs 28.50" in text


def test_pack_price_never_prints_an_incorrect_unit_multiplication():
    service = make_service([make_named("Sample", 10, "4.00", "30.00")])
    text = service.to_text(service.build(7))
    assert "10 x Rs 4.00" not in text
    assert "10 units (pack price)" in text


def test_receipt_preserves_full_store_details_and_large_prices():
    service = make_service([make_named("Sample", 1, "9999999999.99", "9999999999.99")])
    receipt = service.build(7)
    receipt.address = "Shop 12, Ground Floor, Main Market, Karachi, Pakistan"
    text = service.to_text(receipt)
    assert receipt.address in " ".join(text.split())
    assert text.count("Rs 9,999,999,999.99") == 2
    assert all(len(line) <= WIDTH for line in text.splitlines())


@pytest.mark.parametrize("method", ["Cash", "Card", "Online"])
def test_pdf_file_is_written(tmp_path, monkeypatch, method):
    from reportlab import rl_config

    # Inspect the actual page stream without adding a PDF reader dependency.
    monkeypatch.setattr(rl_config, "pageCompression", 0)
    service = make_service()
    path = tmp_path / "sample receipt.pdf"
    receipt = service.build(7)
    receipt.sale.payment_method = method
    service.to_pdf(receipt, str(path))
    pdf = path.read_bytes()
    assert pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
    for line in service.to_text(receipt).splitlines():
        assert line.encode("ascii") in pdf
    assert b"Rs 28.50" in pdf and method.encode("ascii") in pdf


def test_pdf_grows_to_fit_many_items(tmp_path, monkeypatch):
    from reportlab import rl_config

    monkeypatch.setattr(rl_config, "pageCompression", 0)
    service = make_service([make_named(f"Product {n:03d}", 1, "0.30", "0.30") for n in range(100)])
    receipt = service.build(7)
    path = tmp_path / "long.pdf"
    service.to_pdf(receipt, str(path))
    pdf = path.read_bytes()
    assert pdf.count(b"Product ") == 100
    assert pdf.index(b"Product 099") < pdf.index(b"Rs 28.50") < pdf.index(b"Thank you!")


def test_print_writes_pdf_and_sends_it_to_the_printer(monkeypatch):
    sent = []
    monkeypatch.setattr(os, "startfile", lambda path, action: sent.append((path, action)), raising=False)
    service = make_service()
    path = service.print_receipt(service.build(7))
    try:
        assert sent == [(path, "print")]
        assert open(path, "rb").read().startswith(b"%PDF")
    finally:
        os.remove(path)


def test_print_without_windows_support_raises(monkeypatch):
    monkeypatch.delattr(os, "startfile", raising=False)
    service = make_service()
    with pytest.raises(OSError):
        service.print_receipt(service.build(7))
