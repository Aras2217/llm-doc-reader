"""Send a PDF or image to Claude and get a validated Invoice back."""
import base64
from dataclasses import dataclass, field
from pathlib import Path

import anthropic

from .checks import check_invoice
from .schema import Invoice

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


class ExtractionError(Exception):
    """The document could not be turned into an Invoice."""


@dataclass
class Result:
    path: str
    invoice: Invoice
    warnings: list[str] = field(default_factory=list)
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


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
    path = Path(path)
    client = client or anthropic.Anthropic()
    response = client.beta.messages.parse(
        model=model,
        max_tokens=16000,
        # If the model declines, the API retries on a fallback model inside the same call.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": effort},
        output_format=Invoice,
        messages=[{"role": "user", "content": [content_block(path), {"type": "text", "text": PROMPT}]}],
    )
    if response.stop_reason == "refusal":
        raise ExtractionError(f"{path.name}: the model declined to process this document")
    if response.stop_reason == "max_tokens":
        raise ExtractionError(f"{path.name}: output was cut off (document too long?)")
    invoice = response.parsed_output
    if invoice is None:
        raise ExtractionError(f"{path.name}: no structured output returned")
    return Result(
        path=str(path),
        invoice=invoice,
        warnings=check_invoice(invoice),
        model=response.model,
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
    )
