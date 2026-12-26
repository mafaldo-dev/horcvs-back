# billing/credits.py

import math
import calendar
from datetime import datetime

from config import (
    MONTHLY_CREDITS,
    CREDIT_RATE_PER_MINUTE,
    CREDIT_PACK_MIN,
    CREDIT_PACK_PRICE_PER_10,
)

from billing.exceptions import InsufficientCreditsError
from db.database import get_db


def calculate_credit_cost(duration_seconds: float) -> int:
    """Calcula o custo do vídeo em créditos."""
    minutes = duration_seconds / 60
    return max(1, math.ceil(minutes * CREDIT_RATE_PER_MINUTE))


def calculate_credit_pack_price(credits: int) -> float:
    """
    Calcula o preço de um pacote avulso de créditos.
    Regra: múltiplos de 10, mínimo 100.
    """
    if credits < CREDIT_PACK_MIN or credits % 10 != 0:
        raise ValueError(
            f"Quantidade inválida. Mínimo de {CREDIT_PACK_MIN} créditos, "
            "em múltiplos de 10."
        )

    units_of_10 = credits / 10
    return round(units_of_10 * CREDIT_PACK_PRICE_PER_10, 2)


def _add_one_month(dt: datetime) -> datetime:
    """
    Soma um mês mantendo o dia quando possível.

    Ex:
    30/08 -> 30/09
    31/01 -> 28/02 ou 29/02
    """
    month = dt.month + 1
    year = dt.year

    if month > 12:
        month = 1
        year += 1

    day = min(
        dt.day,
        calendar.monthrange(year, month)[1]
    )

    return dt.replace(
        year=year,
        month=month,
        day=day,
    )


def _get_next_reset(reset_at: float | None, created_at: float) -> float:
    """
    Calcula o próximo reset mensal.

    Se já existe um reset cadastrado, avança um mês a partir dele.
    Caso contrário, usa a data de cadastro.
    """
    if reset_at:
        base = datetime.fromtimestamp(reset_at)
    else:
        base = datetime.fromtimestamp(created_at)

    return _add_one_month(base).timestamp()


def refresh_monthly_credits(conn, user) -> dict:
    """
    Verifica se chegou o momento da renovação mensal.

    Os créditos comprados nunca são alterados.

    O saldo mensal é substituído pelo limite mensal do plano.
    """

    now = datetime.now().timestamp()

    reset_at = user["credits_reset_at"]

    if not reset_at or now < reset_at:
        return {
            "monthly_credits": user["monthly_credits"],
            "purchased_credits": user["purchased_credits"],
            "balance": (
                user["monthly_credits"]
                + user["purchased_credits"]
            ),
            "reset_at": reset_at,
        }

    monthly_limit = MONTHLY_CREDITS.get(user["plan"], 100)

    # Plano sem limite mensal.
    if monthly_limit is None:
        monthly_limit = 0

    next_reset = _get_next_reset(
        reset_at,
        user["created_at"],
    )

    # Caso o servidor tenha ficado desligado por vários meses,
    # avança até encontrar a próxima data futura.
    while next_reset <= now:
        next_reset = _get_next_reset(next_reset, user["created_at"])

    monthly_credits = monthly_limit
    purchased_credits = user["purchased_credits"]

    total = monthly_credits + purchased_credits

    conn.execute(
        """
        UPDATE users
        SET
            monthly_credits = ?,
            credits_balance = ?,
            credits_reset_at = ?,
            credits_locked = 0
        WHERE id = ?
        """,
        (
            monthly_credits,
            total,
            next_reset,
            user["id"],
        ),
    )

    return {
        "monthly_credits": monthly_credits,
        "purchased_credits": purchased_credits,
        "balance": total,
        "reset_at": next_reset,
    }


def check_and_debit_credits(user_id: str, cost: int) -> dict:
    """
    Atualiza o ciclo mensal, verifica saldo e debita créditos.

    Ordem de consumo:
    1. Créditos mensais
    2. Créditos comprados

    Créditos comprados nunca são resetados.
    """

    with get_db() as conn:

        user = conn.execute(
            "SELECT * FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()

        if not user:
            raise InsufficientCreditsError(
                "Usuário não encontrado."
            )

        # Primeiro verifica se chegou o reset mensal.
        refreshed = refresh_monthly_credits(conn, user)

        monthly_credits = refreshed["monthly_credits"]
        purchased_credits = refreshed["purchased_credits"]
        balance = refreshed["balance"]
        reset_at = refreshed["reset_at"]

        if balance < cost:
            if reset_at:
                reset_date = datetime.fromtimestamp(
                    reset_at
                ).strftime("%d/%m/%Y às %H:%M")

                raise InsufficientCreditsError(
                    f"Créditos insuficientes. Você tem {balance} "
                    f"créditos. Novos créditos mensais serão liberados "
                    f"em {reset_date}.",
                    locked_until=reset_at,
                )

            raise InsufficientCreditsError(
                f"Créditos insuficientes. Você tem {balance} "
                f"e esse vídeo custa {cost}."
            )

        # --------------------------------------------------
        # CONSUME PRIMEIRO OS CRÉDITOS MENSAIS
        # --------------------------------------------------

        if monthly_credits >= cost:

            monthly_credits -= cost

        else:

            remaining_cost = cost - monthly_credits

            monthly_credits = 0
            purchased_credits -= remaining_cost

        # Novo saldo total.
        new_balance = monthly_credits + purchased_credits

        conn.execute(
            """
            UPDATE users
            SET
                monthly_credits = ?,
                purchased_credits = ?,
                credits_balance = ?,
                credits_locked = 0
            WHERE id = ?
            """,
            (
                monthly_credits,
                purchased_credits,
                new_balance,
                user_id,
            ),
        )

        return {
            "balance": new_balance,
            "monthly_credits": monthly_credits,
            "purchased_credits": purchased_credits,
            "locked": False,
            "reset_at": reset_at,
        }