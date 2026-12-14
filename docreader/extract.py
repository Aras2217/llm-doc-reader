"""Send a PDF or image to Claude and get a validated Invoice or Receipt back."""
import base64
from dataclasses import dataclass, field
from pathlib import Path

import anthropic

from .checks import check_invoice, check_receipt
from .schema import Invoice, Receipt

DEFAULT_MODEL = "claude-opus-5-5"

IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

PROMPT = (
    "Extract the invoice in this document into the required JSON schema.\n"
    "- Copy numbers exactly as printed; do not recompute or correct them.\n"
    "- Dates as YYYY-MM-DD. Currency as an ISO 4217 code.\n"
    "- Use null for optional fields that are not on the document.\n"
    "- If there is no tax line, tax_total is 0."
)

RECEIPT_PROMPT = (
    "Extract the receipt in this document into the required JSON schema.\n"
    "- Copy numbers exactly as printed; do not recompute or correct them.\n"
    "- Date as YYYY-MM-DD, time as 24-hour HH:MM. Currency as an ISO 4217 code.\n"
    "- Use null for optional fields that are not on the document; subtotal is null unless a "
    "pre-tax subtotal is printed.\n"
    "- payment_method is cash, card or other, or null if the receipt does not say.\n"
    "- If there is no tax line, tax_total is 0."
)

# doc_type -> (schema, prompt, checks)
DOC_TYPES = {
    "invoice": (Invoice, PROMPT, check_invoice),
    "receipt": (Receipt, RECEIPT_PROMPT, check_receipt),
}


class ExtractionError(Exception):
    """The document could not be turned into an Invoice or Receipt."""


@dataclass
class Result:
    path: str
    document: Invoice | Receipt
    warnings: list[str] = field(default_factory=list)
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    doc_type: str = "invoice"

    @property
    def invoice(self) -> Invoice | Receipt:
        """Kept for backward compatibility; same object as `document`."""
        return self.document


def content_block(path: Path) -> dict:
    """Build the Messages API content block for a PDF or image file."""
    data = base64.standard_b64encode(path.read_bytes()).decode("utf-8")
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}}
    if suffix in IMAGE_TYPES:
        return {"type": "image", "source": {"type": "base64", "media_type": IMAGE_TYPES[suffix], "data": data}}
    raise ExtractionError(f"unsupported file type: {path.name} (use PDF, PNG, JPG, WEBP or GIF)")


def extract_invoice(path: str | Path, client=None, model: str = DEFAULT_MODEL, effort: str = "low") -> Result:
    return extract_document(path, doc_type="invoice", client=client, model=model, effort=effort)


def extract_document(path: str | Path, doc_type: str = "invoice", client=None, model: str = DEFAULT_MODEL,
                     effort: str = "low") -> Result:
    if doc_type not in DOC_TYPES:
        raise ValueError(f"unknown doc_type {doc_type!r} (use one of: {', '.join(DOC_TYPES)})")
    schema, prompt, check = DOC_TYPES[doc_type]
    path = Path(path)
    client = client or anthropic.Anthropic()
    response = client.beta.messages.parse(
        model=model,
        max_tokens=16000,
        # If the model declines, the API retries on a fallback model inside the same call.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": effort},
        output_format=schema,
        messages=[{"role": "user", "content": [content_block(path), {"type": "text", "text": prompt}]}],
    )
    if response.stop_reason == "refusal":
        raise ExtractionError(f"{path.name}: the model declined to process this document")
    if response.stop_reason == "max_tokens":
        raise ExtractionError(f"{path.name}: output was cut off (document too long?)")
    document = response.parsed_output
    if document is None:
        raise ExtractionError(f"{path.name}: no structured output returned")
    return Result(
        path=str(path),
        document=document,
        warnings=check(document),
        model=response.model,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        doc_type=doc_type,
    )
