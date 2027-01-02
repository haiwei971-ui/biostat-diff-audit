"""Read bounded CSV or values-only Excel .xlsx exports without loading formulas."""
from importlib.resources import files
import csv
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from pathlib import Path
import posixpath
import re
import unicodedata
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
import zlib

from biostat_audit.inputs import read_local
from biostat_audit.verification import digest
from .erp import OPTIONAL, PROFILES, SAP_EXTRA, day, normalize_export
from .purchasing import MAX_ROWS, quantity

BASE = ("po_id", "po_line", "supplier_id", "item_id")
LAYOUT = {
    "orders": BASE + ("po_qty", "po_unit_price", "po_currency", "po_uom"),
    "receipts": BASE + ("receipt_id", "receipt_line", "received_qty", "receipt_uom"),
    "invoices": BASE + ("invoice_id", "invoice_line", "invoice_qty", "invoice_unit_price",
                        "invoice_currency", "invoice_uom"),
}
SHEETS = {"orders": ("orders", "purchase orders", "po", "采购订单", "采购单"),
          "receipts": ("receipts", "goods receipts", "gr", "收货", "收货单", "入库单"),
          "invoices": ("invoices", "invoice", "发票", "采购发票")}
ALIASES = {
    "po_id": ("po", "po number", "po no", "purchase order number", "purchase order", "order id", "采购订单号", "采购单号", "订单号"),
    "po_line": ("po item", "po line id", "po line no", "order line", "po line number", "订单行号", "采购订单行号", "采购行号"),
    "supplier_id": ("supplier", "supplier number", "vendor number", "vendor", "vendor id", "供应商", "供应商编码", "供应商编号"),
    "item_id": ("item", "sku", "material", "material id", "物料", "物料号", "物料编码", "产品编码"),
    "po_qty": ("ordered qty", "order quantity", "采购数量", "订购数量", "订单数量"),
    "received_qty": ("receipt qty", "received quantity", "收货数量", "入库数量"),
    "invoice_qty": ("invoiced qty", "billed qty", "invoice quantity", "开票数量", "发票数量"),
    "po_unit_price": ("po price", "订单单价", "采购单价"),
    "invoice_unit_price": ("invoice price", "开票单价", "发票单价"),
    "receipt_id": ("receipt number", "receipt no", "goods receipt", "gr id", "gr number", "收货单号", "入库单号"),
    "receipt_line": ("gr line", "receipt line number", "收货行号", "入库行号", "收货单行号"),
    "invoice_id": ("invoice", "invoice no", "invoice number", "发票号", "发票号码"),
    "invoice_line": ("invoice line number", "发票行号", "开票行号"),
}
GENERIC = {"qty": ("quantity", "qty", "数量"), "unit_price": ("unit price", "单价"),
           "currency": ("currency", "币种", "货币", "货币代码"), "uom": ("uom", "unit", "unit of measure", "单位", "计量单位")}
MAX_COLS = 256
MAX_FILE = 8_000_000
MAX_XML = 40_000_000
MAX_CELLS = 400_000


class TableError(ValueError):
    """Messages contain a fixed role, physical row or canonical field, never raw contents."""


def normalized(s):
    return re.sub(r"[ _./#-]+", "", unicodedata.normalize("NFKC", s).strip().casefold())


def header_map(role, header, profile="standard"):
    columns = {}
    extra = dict(OPTIONAL[role])
    extra["entity_id"] = ("BUKRS", "company code", "legal entity id")
    if profile == "sap":
        extra.update(SAP_EXTRA[role])
    if profile == "oracle" and role == "receipts":
        extra.update(transaction_type=("transaction type",))
    for name in (*LAYOUT[role], *extra):
        labels = (name, *ALIASES.get(name, ()), *extra.get(name, ()), *PROFILES[profile].get(name, ()))
        for suffix, synonyms in GENERIC.items():
            if name not in extra and name.endswith("_" + suffix):
                labels += synonyms
        choices = set(map(normalized, labels))
        found = [i for i, value in enumerate(header) if normalized(value) in choices]
        if not found and (name in extra or (profile == "sap" and name == "invoice_unit_price")):
            continue
        if len(found) != 1:
            raise TableError(f"Expected one column for {name}.")
        columns[name] = found[0]
    if profile == "sap":
        if role == "invoices" and not ({"invoice_unit_price", "line_amount"} & set(columns)):
            raise TableError("Expected WRBTR or invoice_unit_price.")
        if role == "orders" and normalized(header[columns["po_unit_price"]]) == "netpr" and "price_unit_qty" not in columns:
            raise TableError("NETPR requires PEINH. Confirm the pricing basis.")
    if len(set(columns.values())) != len(columns):
        raise TableError("Ambiguous column mapping.")
    return columns


class NonText(str):
    """Excel dates and booleans cannot identify a line or provide a measure."""


class Numeric(str):
    """Excel stored a number rather than an identifier string."""


def clean(name, cell, decimal_comma=False, epoch1904=False):
    if name.endswith("_date") and (not isinstance(cell, NonText) or "-" in cell):
        return day(cell, isinstance(cell, Numeric), epoch1904)
    if name == "reference_unit_price" and not cell.strip():
        return None
    if isinstance(cell, NonText):
        raise ValueError
    value = cell.strip()
    if not value and name in ("po_id", "po_line"):
        return ""
    if not value or len(value) > 128 or not value.isprintable():
        raise ValueError
    if name.endswith(("_qty", "_unit_price")) or name == "line_amount":
        if isinstance(cell, Numeric):
            amount = Decimal(value)
            if not amount.is_finite() or abs(amount.as_tuple().exponent) > 32:
                raise ValueError
            value = format(amount, "f")
        elif decimal_comma:
            if "." in value:
                raise ValueError
            value = value.replace(",", ".")
        n = quantity(value)
        if not n and name.endswith("_qty") and name != "received_qty":
            raise ValueError
        return n
    if name.endswith("_currency"):
        if not re.fullmatch("[a-zA-Z]{3}", value):
            raise ValueError
        return value.upper()
    if name.endswith("_uom"):
        if not re.fullmatch("[a-zA-Z0-9_/-]{1,16}", value):
            raise ValueError
        return value.upper()
    if isinstance(cell, Numeric):
        if not re.fullmatch(r"[0-9]{1,15}(?:\.0+)?", value):
            raise ValueError
        value = value.split(".")[0]
    return value.casefold()


def records(role, rows, decimal_comma=False, profile="standard", epoch1904=False):
    result, mapping = [], None
    for line, cells in rows:
        if len(cells) > MAX_COLS:
            raise TableError("More than 256 columns.")
        if not any(v.strip() for v in cells):
            continue
        if mapping is None:
            mapping = header_map(role, cells, profile)
            width = len(cells)
            if role == "receipts" and "receipt_date" in mapping:
                label = normalized(cells[mapping["receipt_date"]])
                basis = {"budat": "posting", "transactiondate": "transaction"}.get(label, "receipt")
            continue
        if len(result) >= MAX_ROWS:
            raise TableError("More than 10,000 rows.")
        if len(cells) > width and any(x.strip() for x in cells[width:]):
            raise TableError(f"Row {line} exceeds the header width.")
        row = {"row": line}
        for name, index in mapping.items():
            try:
                row[name] = clean(name, cells[index] if index < len(cells) else "", decimal_comma, epoch1904)
                if role == "orders" and name in ("po_id", "po_line") and not row[name]:
                    raise ValueError
            except (InvalidOperation, ValueError, OverflowError):
                raise TableError(f"Check {name} at row {line}.") from None
        try:
            normalize_export(row, role, profile)
            if "receipt_date" in mapping:
                row["date_basis"] = basis
            if row.get("transaction_type", "receive") != "receive":
                raise ValueError
        except (ValueError, InvalidOperation, OverflowError):
            raise TableError(f"Check price basis, document year or movement type at row {line}.") from None
        result.append(row)
    if mapping is None:
        raise TableError("Missing column headers.")
    return result


def csv_rows(raw, *, limit=MAX_ROWS):
    text = raw.decode("utf-8-sig")
    if "\0" in text:
        raise TableError("Expected a UTF-8 text export.")
    first = next((s for s in text.splitlines() if s.strip()), "")
    delimiter = max((",", ";", "\t"), key=first.count)
    reader = csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True)
    for n, row in enumerate(reader, 1):
        if n != reader.line_num or n > limit + 100:
            raise TableError("Use a single physical line per record within the row limit.")
        yield n, row


def local(tag):
    return tag.rsplit("}", 1)[-1]


class Book:
    """Support the ordinary OOXML workbook layout. Resolve internal worksheet parts only."""

    def __init__(self, archive):
        self.z = archive
        files = archive.infolist()
        if (len(files) > 512 or len({i.filename.casefold() for i in files}) != len(files)
                or sum(i.file_size for i in files) > MAX_XML
                or any(i.flag_bits & 1 or i.compress_type not in (ZIP_DEFLATED, ZIP_STORED)
                       or i.filename.lower().endswith("vbaproject.bin") for i in files)):
            raise TableError("Unsupported Excel container or size.")
        self.remaining = MAX_XML
        rels = {}
        for x in self.xml("xl/_rels/workbook.xml.rels"):
            if x.get("Type", "").endswith("/worksheet"):
                if x.get("TargetMode", "Internal") != "Internal" or x.get("Id") in rels:
                    raise TableError("Invalid worksheet relationship.")
                target = posixpath.normpath(posixpath.join("xl", x.attrib["Target"])).lstrip("/")
                if not re.fullmatch(r"xl/worksheets/[^/]+\.xml", target):
                    raise TableError("Unsupported worksheet path.")
                rels[x.attrib["Id"]] = target
        self.sheets = {}
        workbook = self.xml("xl/workbook.xml")
        props = workbook.find("{*}workbookPr")
        self.epoch1904 = props is not None and props.get("date1904", "").lower() in ("true", "1")
        for sheet in workbook.findall("{*}sheets/{*}sheet"):
            name = normalized(sheet.attrib["name"])
            rid = next((v for k, v in sheet.items() if local(k) == "id"), None)
            if not name or name in self.sheets or rid not in rels or rels[rid] in self.sheets.values():
                raise TableError("Ambiguous or unsupported worksheet.")
            self.sheets[name] = rels[rid]
        self.strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            self.strings = [self.string(x) for x in self.xml("xl/sharedStrings.xml").findall("{*}si")]

    def xml(self, name):
        info = self.z.getinfo(name)
        self.remaining -= info.file_size
        if self.remaining < 0:
            raise TableError("Excel content is too large.")
        text = self.z.read(info).decode("utf-8-sig")
        if "\0" in text or re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.I):
            raise TableError("Unsupported XML declaration.")
        return ET.fromstring(text)

    @staticmethod
    def string(node):
        if node is None:
            return ""
        return "".join(t.text or "" for t in node.findall("{*}t") + node.findall("{*}r/{*}t"))

    def cell(self, node):
        if node.find("{*}f") is not None:
            raise TableError("Formula in source data. Export values only.")
        kind = node.get("t", "n")
        raw = node.findtext("{*}v", "")
        if kind == "inlineStr":
            return self.string(node.find("{*}is"))
        if kind == "s":
            if not raw.isdigit() or len(raw) > 8 or int(raw) >= len(self.strings):
                raise TableError("Invalid shared string.")
            return self.strings[int(raw)]
        if kind not in ("n", "str", "d", "b"):
            raise TableError("Excel error or unsupported cell.")
        if kind in ("b", "d"):
            return NonText(raw)
        return Numeric(raw) if kind == "n" else raw

    def rows(self, role, combined):
        choices = {normalized(x) for x in SHEETS[role]}
        found = [v for k, v in self.sheets.items() if k in choices]
        if not combined and len(self.sheets) == 1:
            found = list(self.sheets.values())
        if len(found) != 1:
            raise TableError(f"Expected one {role} sheet.")
        sheet = self.xml(found[0])
        if sheet.find("{*}mergeCells") is not None:
            raise TableError("Remove merged cells from the input sheet.")
        previous = cells = 0
        for row in sheet.findall("{*}sheetData/{*}row"):
            n = int(row.attrib["r"])
            if not previous < n <= MAX_ROWS + 100:
                raise TableError("Invalid Excel row index.")
            previous, values = n, []
            for c in row.findall("{*}c"):
                cells += 1
                ref = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]*)", c.attrib["r"])
                if not ref or int(ref[2]) != n or cells > MAX_CELLS:
                    raise TableError("Invalid Excel cell index or size.")
                column = 0
                for char in ref[1]:
                    column = column * 26 + ord(char) - 64
                if not len(values) < column <= MAX_COLS:
                    raise TableError("Invalid Excel column order or size.")
                values.extend([""] * (column - 1 - len(values)))
                values.append(self.cell(c))
            yield n, values


def load_tables(paths, *, demo=False, decimal_comma=False, profile="standard", pilot=False):
    """One workbook or three explicitly assigned roles. Bind all original bytes."""
    tables, sources = {}, {}
    role = "workbook"
    try:
        if demo or pilot:
            paths = {key: ("pilot-" if pilot else "") + key + ".csv" for key in LAYOUT}
        if set(paths) not in ({"workbook"}, set(LAYOUT)):
            raise TableError("Choose one workbook or all three files.")
        for kind, path in paths.items():
            role = kind
            raw = (files("harvey_review").joinpath(path).read_bytes() if demo or pilot
                   else read_local(Path(path), MAX_FILE, follow_links=False))
            if not 0 < len(raw) <= MAX_FILE:
                raise TableError("Expected a nonempty file up to 8 MB.")
            suffix = Path(path).suffix.lower()
            sources[kind] = {"format": suffix[1:], "sha256": digest(raw)}
            if suffix == ".xlsx":
                with ZipFile(BytesIO(raw)) as z:
                    book = Book(z)
                    for role in (LAYOUT if kind == "workbook" else [kind]):
                        tables[role] = records(role, book.rows(role, kind == "workbook"),
                                               profile=profile, epoch1904=book.epoch1904)
            elif kind != "workbook" and suffix in (".csv", ".tsv"):
                tables[role] = records(role, csv_rows(raw), decimal_comma, profile)
            else:
                raise TableError("Use XLSX or separate UTF-8 CSV files.")
        entities = {r["entity_id"] for rows in tables.values() for r in rows if "entity_id" in r}
        if len(entities) > 1:
            raise TableError("Multiple purchasing entities. Supply one entity per run.")
        if not any(tables.values()):
            raise TableError("No data rows in the three tables.")
        return tables, sources
    except TableError as exc:
        raise TableError(f"{role} · {exc}") from None
    except (OSError, KeyError, IndexError, TypeError, ValueError, OverflowError, RuntimeError,
            csv.Error, BadZipFile, ET.ParseError, zlib.error, EOFError):
        raise TableError(f"{role} · Cannot read this export. Check format and encoding.") from None
