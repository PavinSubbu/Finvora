"""Indian & generic bank statement parser for CSV and text-based PDF files."""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import List, Optional, Tuple

try:
    import pypdfium2 as pdfium

    PDF_AVAILABLE = True
except Exception:
    pdfium = None
    PDF_AVAILABLE = False

_TWO_PLACES = Decimal("0.01")

_INTERNAL_TRANSFER_RE = re.compile(
    r"(?i)\b(?:self\s*transfer|own\s*account|internal\s*transfer|fund\s*transfer\s*to\s*self|"
    r"sweep\s*(?:in|out)|credit\s*card\s*bill\s*payment|cc\s*bill\s*pay|auto\s*sweep|"
    r"savings\s*to\s*fd|fd\s*sweep)\b"
)
_REF_IN_DESC_RE = re.compile(
    r"(?i)(?:upi[/\s\-:]|neft[/\s\-:]|imps[/\s\-:]|rtgs[/\s\-:]|ref[:\s#\-]*)([A-Za-z0-9]{6,26})"
)
_DATE_FMTS = (
    re.compile(r"^(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})$"),
    re.compile(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](20\d{2}|19\d{2}|\d{2})$"),
    re.compile(
        r"^(\d{1,2})[\s\-/]+(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*[\s\-/,]+(20\d{2}|\d{2})$",
        re.IGNORECASE,
    ),
)
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
_PDF_ROW_RE = re.compile(
    r"^(\d{1,2}[/\-]\d{1,2}[/\-](?:20\d{2}|\d{2})|\d{4}[/\-]\d{1,2}[/\-]\d{1,2})\s+(.+?)\s+"
    r"([\d,]+\.\d{2})\s*(Cr|Dr|CR|DR)?(?:\s+([\d,]+\.\d{2}))?$"
)


class StatementParseError(ValueError):
    """Raised when a statement file cannot be parsed safely."""


@dataclass
class ParsedRow:
    tx_date: date
    description: str
    debit: Optional[Decimal]
    credit: Optional[Decimal]
    balance: Optional[Decimal]
    reference: str
    is_internal_transfer: bool


def _to_decimal(raw: object) -> Optional[Decimal]:
    text = str(raw or "").strip()
    if not text or text in {"-", "--", "N/A", "NA", "nil"}:
        return None
    cleaned = re.sub(r"[₹$€£,\s]|(?i:inr|rs\.?|cr|dr)", "", text)
    if not cleaned:
        return None
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    try:
        val = Decimal(cleaned).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None
    if not val.is_finite() or abs(val) > Decimal("1000000000.00"):
        return None
    return val


def _parse_date(raw: object) -> Optional[date]:
    text = re.sub(r"\s+", " ", str(raw or "").strip().split(" ")[0] if "T" not in str(raw or "") else str(raw).split("T")[0])
    # Preserve spaces for "12 Jan 2026"
    full = re.sub(r"\s+", " ", str(raw or "").strip())
    for candidate in (full, text):
        m = _DATE_FMTS[0].match(candidate)
        if m:
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                continue
        m = _DATE_FMTS[1].match(candidate)
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if y < 100:
                y += 2000
            try:
                return date(y, mo, d)
            except ValueError:
                continue
        m = _DATE_FMTS[2].match(candidate)
        if m:
            d = int(m.group(1))
            mo = _MONTHS.get(m.group(2).lower()[:3])
            y = int(m.group(3))
            if y < 100:
                y += 2000
            if mo:
                try:
                    return date(y, mo, d)
                except ValueError:
                    continue
    return None


def _extract_reference(desc: str, explicit_ref: str = "") -> str:
    ref = re.sub(r"\s+", " ", (explicit_ref or "").strip())
    if ref and ref not in {"-", "N/A", "NA"}:
        return ref[:100]
    m = _REF_IN_DESC_RE.search(desc or "")
    return m.group(1)[:100] if m else ""


def _detect_header_row(rows: List[List[str]]) -> Tuple[Optional[int], dict]:
    """Identify header row and map Indian bank column names (HDFC/ICICI/SBI/Axis/Kotak)."""
    aliases = {
        "date": ("txn date", "transaction date", "value date", "date", "tran date", "posting date"),
        "description": ("narration", "description", "particulars", "transaction remarks", "remarks", "details"),
        "debit": ("withdrawal amt.", "withdrawal amt", "withdrawal amount", "debit", "debit amount", "dr", "withdrawal"),
        "credit": ("deposit amt.", "deposit amt", "deposit amount", "credit", "credit amount", "cr", "deposit"),
        "amount": ("amount", "transaction amount", "amt"),
        "type": ("type", "cr/dr", "dr/cr", "debit/credit"),
        "balance": ("closing balance", "balance", "running balance", "bal"),
        "reference": ("chq./ref.no.", "chq/ref no", "ref no", "reference", "cheque no", "utr", "txn id", "ref."),
    }
    for idx, row in enumerate(rows[:30]):
        norm = [re.sub(r"\s+", " ", (cell or "").strip().lower()) for cell in row]
        if len([c for c in norm if c]) < 3:
            continue
        mapping = {}
        for field, names in aliases.items():
            for col_idx, col_name in enumerate(norm):
                if col_idx in mapping.values():
                    continue
                if col_name in names or any(col_name.startswith(n) for n in names if len(n) >= 4):
                    mapping[field] = col_idx
                    break
        if "date" in mapping and "description" in mapping and (
            "debit" in mapping or "credit" in mapping or "amount" in mapping
        ):
            return idx, mapping
    return None, {}


def _detect_bank_format(header_cells: List[str], full_text: str) -> str:
    joined = " ".join(header_cells).lower() + " " + full_text[:1000].lower()
    if "hdfc" in joined or "chq./ref.no." in joined or "withdrawal amt." in joined:
        return "hdfc"
    if "icici" in joined or "transaction remarks" in joined:
        return "icici"
    if "state bank" in joined or "sbi" in joined or "txn date" in joined:
        return "sbi"
    if "axis bank" in joined or "axis" in joined:
        return "axis"
    if "kotak" in joined:
        return "kotak"
    return "generic"


def _parse_csv_bytes(data: bytes) -> Tuple[List[ParsedRow], str]:
    decoded = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            decoded = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not decoded or not decoded.strip():
        raise StatementParseError("Statement CSV file is empty or unreadable.")

    sample = decoded[:4096]
    delimiter = ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","

    reader = csv.reader(io.StringIO(decoded), delimiter=delimiter)
    all_rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not all_rows:
        raise StatementParseError("No transaction rows found in CSV file.")

    header_idx, mapping = _detect_header_row(all_rows)
    if header_idx is None:
        raise StatementParseError(
            "Could not detect bank statement columns. Include Date, Description/Narration, and Debit/Credit or Amount headers."
        )

    bank_format = _detect_bank_format(all_rows[header_idx], decoded)
    parsed: List[ParsedRow] = []

    for raw in all_rows[header_idx + 1 :]:
        if len(raw) <= max(mapping["date"], mapping["description"]):
            continue
        tx_date = _parse_date(raw[mapping["date"]])
        if tx_date is None:
            continue
        desc = re.sub(r"\s+", " ", (raw[mapping["description"]] or "").strip())[:255]
        if not desc:
            continue

        debit = None
        credit = None
        if "debit" in mapping and mapping["debit"] < len(raw):
            v = _to_decimal(raw[mapping["debit"]])
            if v is not None and abs(v) > 0:
                debit = abs(v)
        if "credit" in mapping and mapping["credit"] < len(raw):
            v = _to_decimal(raw[mapping["credit"]])
            if v is not None and abs(v) > 0:
                credit = abs(v)

        if debit is None and credit is None and "amount" in mapping and mapping["amount"] < len(raw):
            raw_amt_cell = raw[mapping["amount"]].strip()
            v = _to_decimal(raw_amt_cell)
            type_hint = (
                raw[mapping["type"]].strip().lower()
                if "type" in mapping and mapping["type"] < len(raw)
                else ""
            )
            if v is not None and abs(v) > 0:
                is_cr = (
                    "cr" in type_hint
                    or "credit" in type_hint
                    or "deposit" in type_hint
                    or raw_amt_cell.lower().endswith("cr")
                )
                is_dr = (
                    "dr" in type_hint
                    or "debit" in type_hint
                    or "withdraw" in type_hint
                    or raw_amt_cell.lower().endswith("dr")
                    or v < 0
                )
                if is_cr and not is_dr:
                    credit = abs(v)
                else:
                    debit = abs(v)

        if debit is None and credit is None:
            continue

        balance = (
            _to_decimal(raw[mapping["balance"]])
            if "balance" in mapping and mapping["balance"] < len(raw)
            else None
        )
        explicit_ref = (
            raw[mapping["reference"]]
            if "reference" in mapping and mapping["reference"] < len(raw)
            else ""
        )
        parsed.append(
            ParsedRow(
                tx_date=tx_date,
                description=desc,
                debit=debit,
                credit=credit,
                balance=balance,
                reference=_extract_reference(desc, explicit_ref),
                is_internal_transfer=bool(_INTERNAL_TRANSFER_RE.search(desc)),
            )
        )
        if len(parsed) >= 500:
            break

    if not parsed:
        raise StatementParseError("No valid bank transactions found after the header row.")
    return parsed, bank_format


def _parse_pdf_bytes(data: bytes) -> Tuple[List[ParsedRow], str]:
    if not PDF_AVAILABLE:
        raise StatementParseError("PDF statement import requires pypdfium2, which is not installed.")
    if not data.startswith(b"%PDF-"):
        raise StatementParseError("Uploaded file is not a valid PDF document.")

    try:
        doc = pdfium.PdfDocument(data)
    except Exception as exc:
        msg = str(exc).lower()
        if "password" in msg:
            raise StatementParseError(
                "Password-protected PDF statements are not supported. Export an unlocked PDF or CSV from your bank."
            ) from exc
        raise StatementParseError("Uploaded PDF is corrupted or cannot be opened.") from exc

    try:
        page_count = min(len(doc), 20)
        if page_count == 0:
            raise StatementParseError("Uploaded PDF contains no pages.")
        text_chunks = []
        for i in range(page_count):
            page = doc[i]
            textpage = None
            try:
                textpage = page.get_textpage()
                raw_txt = (textpage.get_text_range() or "").replace("\r\n", "\n").replace("\r", "\n")
                text_chunks.append(raw_txt)
            finally:
                if textpage is not None:
                    textpage.close()
                page.close()
    finally:
        doc.close()

    full_text = "\n".join(text_chunks).strip()
    if len(full_text) < 30:
        raise StatementParseError(
            "PDF contains no extractable text (scanned PDFs are not supported here; export CSV from your bank)."
        )

    bank_format = _detect_bank_format([], full_text)
    parsed: List[ParsedRow] = []
    for raw_line in full_text.splitlines():
        line = re.sub(r"\s+", " ", raw_line.strip())
        m = _PDF_ROW_RE.match(line)
        if not m:
            continue
        tx_date = _parse_date(m.group(1))
        if tx_date is None:
            continue
        desc = m.group(2).strip()[:255]
        amt = _to_decimal(m.group(3))
        if amt is None or amt <= 0:
            continue
        flag = (m.group(4) or "").upper()
        bal = _to_decimal(m.group(5)) if m.group(5) else None
        is_credit = flag == "CR" or bool(
            re.search(r"(?i)\b(?:salary|credited|refund|interest|deposit|received)\b", desc)
            and flag != "DR"
        )
        parsed.append(
            ParsedRow(
                tx_date=tx_date,
                description=desc,
                debit=None if is_credit else amt,
                credit=amt if is_credit else None,
                balance=bal,
                reference=_extract_reference(desc),
                is_internal_transfer=bool(_INTERNAL_TRANSFER_RE.search(desc)),
            )
        )
        if len(parsed) >= 500:
            break

    if not parsed:
        raise StatementParseError(
            "Could not extract transaction rows from this PDF statement. Try exporting CSV from net banking."
        )
    return parsed, bank_format


def parse_statement_bytes(data: bytes, filename: str) -> Tuple[List[ParsedRow], str, str]:
    """Parse CSV or text-based PDF bank statement bytes.

    Returns (rows, file_type, bank_format).
    """
    if not data:
        raise StatementParseError("Uploaded statement file is empty.")
    lower_name = (filename or "").lower()
    if lower_name.endswith(".pdf"):
        rows, bank = _parse_pdf_bytes(data)
        return rows, "pdf", bank
    if lower_name.endswith(".csv"):
        rows, bank = _parse_csv_bytes(data)
        return rows, "csv", bank
    raise StatementParseError("Unsupported format. Upload a .csv or text-based .pdf bank statement.")
