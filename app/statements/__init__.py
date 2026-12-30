"""Phase 12 Bank Statement Import package (CSV and text-based PDF)."""

from app.statements.parser import parse_statement_bytes

__all__ = ["parse_statement_bytes"]
