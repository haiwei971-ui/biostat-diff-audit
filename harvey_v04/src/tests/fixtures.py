"""OOXML fixture from v0.3 test_three_way.py, MIT."""
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

def fixture(sheets, *, formula=False, doctype=False, merge=False, macro=False, external=False):
    """Minimal OOXML reader fixtures. Exercise shared strings, inline text and numbers."""
    target = BytesIO()
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    links, books, shared = [], [], []
    with ZipFile(target, "w", ZIP_DEFLATED) as z:
        for number, (title, records) in enumerate(sheets.items(), 1):
            part = f"worksheets/sheet{number}.xml"
            mode = 'TargetMode="External"' if external else ""
            links.append(f'<Relationship Id="s{number}" Target="{part}" Type="{rel}/worksheet" {mode}/>')
            books.append(f'<sheet name="{title}" sheetId="{number}" r:id="s{number}"/>')
            rows = []
            for i, row in enumerate(records, 1):
                cells = []
                for j, value in enumerate(row):
                    if not value:
                        continue
                    ref = f"{chr(65+j)}{i}"
                    value = escape(value)
                    if formula and ref == "B2":
                        cell = '<f>1+2</f><v>3</v>'
                        kind = "n"
                    elif i == 1:
                        cell, kind = f"<v>{len(shared)}</v>", "s"
                        shared.append(f"<si><t>{value}</t></si>")
                    elif value.isdigit() and not value.startswith("0"):
                        cell, kind = f"<v>{value}</v>", "n"
                    else:
                        cell, kind = f"<is><t>{value}</t></is>", "inlineStr"
                    cells.append(f'<c r="{ref}" t="{kind}">{cell}</c>')
                rows.append(f'<row r="{i}">{"".join(cells)}</row>')
            tail = '<mergeCells/>' if merge else ''
            z.writestr("xl/" + part, f'<worksheet xmlns="{ns}"><sheetData>{"".join(rows)}</sheetData>{tail}</worksheet>')
        if macro:
            z.writestr("xl/vbaProject.bin", b"dummy")
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships>' + "".join(links) + '</Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{ns}">{"".join(shared)}</sst>')
        start = '<!DOCTYPE workbook>' if doctype else ''
        z.writestr("xl/workbook.xml", start + f'<workbook xmlns="{ns}" xmlns:r="{rel}">'
                   f'<sheets>{"".join(books)}</sheets></workbook>')
    return target.getvalue()
