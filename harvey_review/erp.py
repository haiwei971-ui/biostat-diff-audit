"""Explicit mappings for flattened, enriched procurement exports."""
from datetime import date, timedelta
from decimal import Decimal, localcontext
import re

OPTIONAL = {
    "orders": {"promised_date": ("promised delivery date", "承诺交货日期", "承诺交期"),
               "reference_unit_price": ("baseline unit price", "基准单价")},
    "receipts": {"receipt_date": ("actual delivery date", "收货日期", "实际收货日期")},
    "invoices": {"invoice_date": ("发票日期", "开票日期")},
}
SAP = dict(po_id=("EBELN",), po_line=("EBELP",), supplier_id=("LIFNR",), item_id=("MATNR",),
           po_qty=("MENGE",), po_unit_price=("NETPR",), po_currency=("WAERS",), po_uom=("MEINS",),
           promised_date=("EINDT",), receipt_id=("MBLNR",), receipt_line=("ZEILE",),
           received_qty=("MENGE",), receipt_uom=("MEINS",), receipt_date=("BUDAT",),
           invoice_id=("BELNR",), invoice_line=("BUZEI",), invoice_qty=("MENGE",),
           invoice_currency=("WAERS",), invoice_uom=("BSTME", "MEINS"), invoice_date=("BLDAT",))
SAP_EXTRA = {
    "orders": {"price_unit_qty": ("PEINH",), "price_uom": ("BPRME",)},
    "receipts": {"movement": ("BWART",), "receipt_year": ("MJAHR",)},
    "invoices": {"line_amount": ("WRBTR",), "invoice_year": ("GJAHR",)},
}
ORACLE = dict(po_id=("PO_NUMBER", "ORDER_NUMBER"), po_line=("PO_LINE_NUMBER", "PO_LINE_NUM"),
              supplier_id=("VENDOR_ID", "SUPPLIER_NUMBER"), item_id=("ITEM_NUMBER", "ITEM_ID"),
              po_qty=("QUANTITY_ORDERED",), po_currency=("CURRENCY_CODE", "DOCUMENT_CURRENCY_CODE"),
              po_uom=("UOM_CODE",), promised_date=("PROMISED_DATE", "PROMISED_DELIVERY_DATE"),
              receipt_id=("RECEIPT_NUM",), receipt_line=("RECEIPT_LINE_NUM", "LINE_NUM"),
              received_qty=("QUANTITY_RECEIVED",), receipt_uom=("UOM_CODE",),
              receipt_date=("TRANSACTION_DATE",), invoice_id=("INVOICE_NUM",),
              invoice_line=("INVOICE_LINE_NUM", "LINE_NUMBER"), invoice_qty=("QUANTITY_INVOICED",),
              invoice_currency=("INVOICE_CURRENCY_CODE", "CURRENCY_CODE"),
              invoice_uom=("UOM_CODE", "PO_UNIT_OF_MEASURE"))
PROFILES = {"standard": {}, "sap": SAP, "oracle": ORACLE}


def day(value, numeric=False, epoch1904=False):
    """Accept unambiguous dates only, including whole Excel serials."""
    value = value.strip()
    if not value:
        return None
    if re.fullmatch(r"[0-9]{8}", value):
        return date(int(value[:4]), int(value[4:6]), int(value[6:]))
    if numeric:
        number = Decimal(value)
        if not number.is_finite() or not 0 <= number <= 2958465 or number != int(number):
            raise ValueError
        if epoch1904:
            return date(1904, 1, 1) + timedelta(days=int(number))
        if number in (0, 60):
            raise ValueError
        return date(1899, 12, 31) + timedelta(days=int(number) - int(number > 60))
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:T00:00:00(?:\.0+)?Z?)?", value):
        return date.fromisoformat(value[:10])
    if re.fullmatch(r"[0-9]{2}\.[0-9]{2}\.[0-9]{4}", value):
        return date(int(value[6:]), int(value[3:5]), int(value[:2]))
    raise ValueError


def normalize_export(row, role, profile):
    if profile != "sap":
        return
    if role == "orders":
        if row.get("price_uom", row["po_uom"]) != row["po_uom"]:
            raise ValueError
        n = row.get("price_unit_qty", 1)
        if not n or int(n) != n:
            raise ValueError
        with localcontext() as ctx:
            ctx.prec = 48
            price = row["po_unit_price"] / n
            if price.as_tuple().exponent < -12:
                raise ValueError
            row["po_unit_price"] = price
    if role == "receipts" and row.get("movement", "101") != "101":
        raise ValueError
    if role == "invoices" and "line_amount" in row:
        with localcontext() as ctx:
            ctx.prec = 48
            amount, qty = row["line_amount"], row["invoice_qty"]
            if "invoice_unit_price" in row and qty * row["invoice_unit_price"] != amount:
                raise ValueError
            row["invoice_unit_price"] = amount / qty
    for kind in ("receipt", "invoice"):
        year = row.get(kind + "_year")
        if year is not None and not re.fullmatch("[0-9]{4}", year):
            raise ValueError
