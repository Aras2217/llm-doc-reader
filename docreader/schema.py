"""The structured shape every invoice is extracted into. Claude's structured outputs
guarantee the response matches this schema; Pydantic validates it on our side."""
from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str
    quantity: float
    unit_price: float = Field(description="Price per unit, before tax")
    amount: float = Field(description="Line total as printed on the invoice")


class Invoice(BaseModel):
    vendor_name: str
    vendor_tax_id: str | None = Field(default=None, description="VAT / tax number if printed")
    customer_name: str | None = None
    invoice_number: str
    invoice_date: str = Field(description="ISO date YYYY-MM-DD")
    due_date: str | None = Field(default=None, description="ISO date YYYY-MM-DD")
    currency: str = Field(description="ISO 4217 code, e.g. EUR, USD, TRY")
    line_items: list[LineItem]
    subtotal: float = Field(description="Total before tax")
    tax_total: float
    total: float = Field(description="Amount due, including tax")
