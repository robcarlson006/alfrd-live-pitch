"""Deterministic ingestion parsers (emails, WhatsApp, PDF and Peppol invoices): every record carries source_file, source_row and raw_hash.

Money is always decimal.Decimal; floats are never used for monetary values.
"""

from .common import IngestError, parse_money
from .eml import EmailRecord, parse_eml
from .pdf_invoice import parse_invoice_pdf
from .peppol import InvoiceLine, ParsedInvoice, parse_peppol_xml
from .whatsapp import TranscriptRecord, WhatsAppEvent, new_events_since, parse_transcript, parse_whatsapp_chat

__all__ = [
    "EmailRecord", "IngestError", "InvoiceLine", "ParsedInvoice", "TranscriptRecord", "WhatsAppEvent",
    "new_events_since", "parse_eml", "parse_invoice_pdf", "parse_money", "parse_peppol_xml",
    "parse_transcript", "parse_whatsapp_chat",
]
