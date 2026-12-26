# billing/plans.py

import sqlite3

from fastapi import HTTPException

from config import PLANS
from billing.models import CheckoutRequest
from billing.credits import calculate_credit_pack_price


def _build_checkout_summary(req: CheckoutRequest, user: sqlite3.Row) -> dict:
    if req.type == "plan":
        plan = next((p for p in PLANS if p["id"] == req.plan_id), None)
        if not plan or plan["price"] is None:
            raise HTTPException(400, "Plano inválido para checkout automático.")
        return {
            "type": "plan", "label": f"Assinatura {plan['name']}",
            "description": plan["pitch"],
            "price": plan["price"], "price_formatted": plan["price_formatted"],
            "recurring": True,
            "includes": plan["features"],
            "faq": [
                {"q": "Posso cancelar quando quiser?", "a": "Sim, o cancelamento é livre a qualquer momento — você continua com acesso até o fim do ciclo já pago."},
                {"q": "Os créditos acumulam se eu não usar tudo?", "a": "Não. Os créditos são renovados mensalmente e não acumulam de um mês pro outro."},
            ],
        }

    if req.type == "credits":
        if not req.credits:
            raise HTTPException(400, "Informe a quantidade de créditos.")
        try:
            price = calculate_credit_pack_price(req.credits)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {
            "type": "credits", "label": f"{req.credits} créditos avulsos",
            "description": "Compra única — os créditos são adicionados ao seu saldo imediatamente após a confirmação, sem assinatura.",
            "price": price, "price_formatted": f"R$ {price:.2f}".replace(".", ","),
            "recurring": False,
            "includes": [f"{req.credits} créditos adicionados ao saldo atual", "Sem expiração por tempo", "Uso imediato após confirmação"],
            "faq": [
                {"q": "Esses créditos substituem os do meu plano?", "a": "Não, eles se somam ao seu saldo atual e são consumidos junto."},
                {"q": "Posso pedir reembolso?", "a": "Créditos ainda não utilizados podem ser reembolsados em até 7 dias — veja a política completa na aba Compras."},
            ],
        }

    if req.type == "watermark_addon":
        return {
            "type": "watermark_addon", "label": "Remoção de marca d'água",
            "description": "Assinatura mensal recorrente, independente do seu plano de créditos — ideal pra quem quer continuar no Free mas sem marca d'água nos vídeos.",
            "price": 39.90, "price_formatted": "R$ 39,90",
            "recurring": True,
            "includes": ["Todos os vídeos gerados saem sem marca d'água", "Funciona com qualquer plano de créditos", "Cancele quando quiser"],
            "faq": [
                {"q": "Preciso assinar o Starter também?", "a": "Não — essa assinatura funciona sozinha, independente do seu plano de créditos."},
                {"q": "Se eu assinar o Starter depois, pago as duas?", "a": "Não, o Starter já inclui remoção de marca — você pode cancelar esse addon."},
            ],
        }

    raise HTTPException(400, "Tipo de checkout inválido.")
