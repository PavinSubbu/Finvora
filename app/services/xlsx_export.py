"""Zero-dependency OOXML (.xlsx) report exporter with formula-injection protection.

All string cells are emitted as inline strings (never Excel formulas) AND
values beginning with =, +, -, @, tab, or carriage return are neutralized with
a leading single quote.
"""

import io
import zipfile
from decimal import Decimal
from xml.sax.saxutils import escape

_DANGEROUS_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_excel_text(value) -> str:
    """Neutralize spreadsheet formula injection and strip illegal XML chars."""
    text = "" if value is None else str(value)
    # Remove XML 1.0 illegal control characters.
    cleaned = "".join(
        ch for ch in text if ch in ("\t", "\n", "\r") or (ord(ch) >= 0x20 and ord(ch) <= 0xD7FF) or (0xE000 <= ord(ch) <= 0xFFFD)
    )
    if cleaned.startswith(_DANGEROUS_PREFIXES):
        return "'" + cleaned
    return cleaned


def _col_letter(index: int) -> str:
    """Convert 0-based column index to Excel column letters (0->A, 26->AA)."""
    out = ""
    n = index + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _cell_xml(row_num: int, col_idx: int, value, style_idx: int = 0) -> str:
    ref = f"{_col_letter(col_idx)}{row_num}"
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        num = float(value)
        if num == num and abs(num) < 1e15:
            return f'<c r="{ref}" s="{style_idx}"><v>{num:.2f}</v></c>' if isinstance(value, (float, Decimal)) else f'<c r="{ref}" s="{style_idx}"><v>{int(value)}</v></c>'
    safe = escape(sanitize_excel_text(value))
    return f'<c r="{ref}" t="inlineStr" s="{style_idx}"><is><t xml:space="preserve">{safe}</t></is></c>'


def build_report_xlsx(report_data: dict) -> bytes:
    """Serialize Phase 9/12 report_data dict into a valid .xlsx workbook."""
    rows_xml = []
    row_num = 1

    def add_row(values, style_idx=0):
        nonlocal row_num
        cells = "".join(_cell_xml(row_num, idx, v, style_idx) for idx, v in enumerate(values))
        rows_xml.append(f'<row r="{row_num}">{cells}</row>')
        row_num += 1

    add_row([report_data.get("title", "Cloud Expense Tracker Report")], style_idx=1)
    add_row(["User", report_data.get("user_name", "")])
    add_row(["Report period", report_data.get("period_label", "")])
    add_row(["Generated", report_data.get("generated_display", "")])
    if report_data.get("category"):
        add_row(["Category filter", report_data["category"]])
    add_row([])

    for section in report_data.get("sections", []):
        add_row([section.get("title", "")], style_idx=1)
        headers = section.get("headers") or []
        if headers:
            add_row(headers, style_idx=1)
        data_rows = section.get("rows") or []
        if data_rows:
            for r in data_rows:
                add_row(r)
        else:
            add_row(["No records found for the selected period."])
        add_row([])

    summary = report_data.get("summary") or []
    if summary:
        add_row(["Summary"], style_idx=1)
        for label, value in summary:
            add_row([label, value])

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(rows_xml)}</sheetData>'
        '</worksheet>'
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Report" sheetId="1" r:id="rId1"/></sheets>'
        '</workbook>'
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font>'
        '</fonts>'
        '<fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
        '<borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        '</cellXfs>'
        '</styleSheet>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '</Types>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '</Relationships>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()
