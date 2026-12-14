"""Arithmetic sanity checks. A model can read a digit wrong; the numbers on a real
invoice or receipt have to add up, so we verify them instead of trusting the extraction blindly."""
from .schema import Invoice, Receipt


def _close(a: float, b: float, tol: float) -> bool:
    return abs(a - b) <= tol


def _check_amounts(items, subtotal: float | None, tax_total: float, total: float, tol: float,
                   empty_msg: str = "no line items found") -> list[str]:
    warnings = []
    for i, li in enumerate(items, start=1):
        if not _close(li.quantity * li.unit_price, li.amount, tol):
            warnings.append(
                f"line {i}: {li.quantity} x {li.unit_price} = {li.quantity * li.unit_price:.2f}, "
                f"but amount is {li.amount:.2f}"
            )
    if subtotal is not None:
        lines_sum = sum(li.amount for li in items)
        if items and not _close(lines_sum, subtotal, tol):
            warnings.append(f"line items sum to {lines_sum:.2f}, but subtotal is {subtotal:.2f}")
        if not _close(subtotal + tax_total, total, tol):
            warnings.append(
                f"subtotal {subtotal:.2f} + tax {tax_total:.2f} = {subtotal + tax_total:.2f}, "
                f"but total is {total:.2f}"
            )
    elif items:
        # No subtotal printed: prices may include tax or not, so accept either reading.
        lines_sum = sum(li.amount for li in items)
        if not (_close(lines_sum, total, tol) or _close(lines_sum + tax_total, total, tol)):
            warnings.append(
                f"items sum to {lines_sum:.2f} ({lines_sum + tax_total:.2f} with tax {tax_total:.2f}), "
                f"but total is {total:.2f}"
            )
    if not items:
        warnings.append(empty_msg)
    return warnings


def check_invoice(inv: Invoice, tol: float = 0.02) -> list[str]:
    """Return human-readable warnings; an empty list means everything adds up."""
    return _check_amounts(inv.line_items, inv.subtotal, inv.tax_total, inv.total, tol)


def check_receipt(rec: Receipt, tol: float = 0.02) -> list[str]:
    """Same checks as invoices. Without a printed subtotal, the total must match the items
    either with tax included in the prices or with tax added on top."""
    return _check_amounts(rec.items, rec.subtotal, rec.tax_total, rec.total, tol, empty_msg="no items found")
