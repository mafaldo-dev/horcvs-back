# billing/routes.py

from fastapi import APIRouter, HTTPException, Depends

from config import PLANS
from billing.models import CheckoutRequest, CreditPackQuoteRequest
from billing.credits import calculate_credit_pack_price
from billing.plans import _build_checkout_summary
from auth.dependencies import get_current_user_required

import logging

router = APIRouter(prefix="/api/billing", tags=["billing"])
logger = logging.getLogger(__name__)


@router.post("/checkout-summary")
async def api_checkout_summary(
    req: CheckoutRequest,
    user=Depends(get_current_user_required)
):
    return _build_checkout_summary(req, user)


@router.post("/create-checkout")
async def api_create_checkout(
    req: CheckoutRequest,
    user=Depends(get_current_user_required)
):
    summary = _build_checkout_summary(req, user)

    logger.info(
        f"[billing] Checkout solicitado (ainda não processado): "
        f"{user['email']} → {summary['label']}"
    )

    return {
        "payment_ready": False,
        "message": (
            "O pagamento via Mercado Pago ainda está sendo configurado. "
            "Volte em breve!"
        ),
        "summary": summary,
    }


@router.get("/plans")
async def api_get_plans():
    return {"plans": PLANS}


@router.post("/credits/quote")
async def api_credits_quote(
    req: CreditPackQuoteRequest,
    user=Depends(get_current_user_required)
):
    try:
        price = calculate_credit_pack_price(req.credits)
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    return {
        "credits": req.credits,
        "price": price,
        "price_formatted": f"R$ {price:.2f}".replace(".", ","),
        "payment_ready": False,
    }


@router.get("/watermark-addon")
async def api_watermark_addon_info(
    user=Depends(get_current_user_required)
):
    return {
        "price": 39.90,
        "price_formatted": "R$ 39,90/mês",
        "active": bool(user["watermark_removed"]),
    }