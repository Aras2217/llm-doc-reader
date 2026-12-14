"""Arithmetic sanity checks. A model can read a digit wrong; the numbers on a real
invoice have to add up, so we verify them instead of trusting the extraction blindly."""
from .schema import Invoice


def _close(a: float, b: float, tol: float) -> bool:
    return abs(a - b) <= tol


def check_invoice(inv: Invoice, tol: float = 0.02) -> list[str]:
    """Return human-readable warnings; an empty list means everything adds up."""
    warnings = []
    for i, li in enumerate(inv.line_items, start=1):
        if not _close(li.quantity * li.unit_price, li.amount, tol):
            warnings.append(
                f"line {i}: {li.quantity} x {li.unit_price} = {li.quantity * li.unit_price:.2f}, "
                f"but amount is {li.amount:.2f}"
            )
    lines_sum = sum(li.amount for li in inv.line_items)
    if inv.line_items and not _close(lines_sum, inv.subtotal, tol):
        warnings.append(f"line items sum to {lines_sum:.2f}, but subtotal is {inv.subtotal:.2f}")
    if not _close(inv.subtotal + inv.tax_total, inv.total, tol):
        warnings.append(
            f"subtotal {inv.subtotal:.2f} + tax {inv.tax_total:.2f} = {inv.subtotal + inv.tax_total:.2f}, "
            f"but total is {inv.total:.2f}"
        )
    if not inv.line_items:
        warnings.append("no line items found")
    return warnings
