# billing/models.py

from pydantic import BaseModel
from typing import Optional


class CheckoutRequest(BaseModel):
    type: str  # "plan" | "credits" | "watermark_addon"
    plan_id: Optional[str] = None
    credits: Optional[int] = None


class CreditPackQuoteRequest(BaseModel):
    credits: int

