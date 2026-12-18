"""Simulate 17 weeks (119 days) of customer contacts by reason for a fictional delivery marketplace, with text for every ticket.

Planted events (the detectors have to find them):
  1. payment spike    card_declined x2.8 for 4 days (days 114-117): a gateway incident
  2. promo spike      coupon_not_applied x1.7 for 3 days (days 92-94): smaller, the kind that is easy to miss
  3. emerging topic   from day 105, tickets about the app crashing after an update start to arrive. They are filed under the
                      existing reason app_problem, so the reason-level count barely moves at first
  4. holiday          day 60, every reason x1.30. Benign, and it is a trap: a detector that fires here is a false alarm

Weekday pattern: Friday to Sunday are busier, Monday to Wednesday quieter. A rule that ignores this fires every weekend.
Run with --no-events for a control month where nothing happens.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

DAYS = 119
START = pd.Timestamp("2026-04-06")  # a Monday
WEEKDAY = np.array([0.88, 0.90, 0.92, 1.00, 1.18, 1.22, 1.10])  # Mon..Sun
# reason: (average contacts per day, cost per contact in R$)
REASONS = {
    "order_status": (95, 4.0), "late_delivery": (80, 6.5), "missing_item": (45, 7.5), "wrong_item": (30, 7.5),
    "refund_status": (55, 6.0), "coupon_not_applied": (35, 5.0), "card_declined": (40, 7.0), "app_problem": (38, 6.0),
    "login_problem": (30, 4.5), "address_change": (28, 3.5), "fee_complaint": (25, 5.5), "courier_behavior": (14, 8.0),
}
PHRASES = {
    "order_status": ["onde esta meu pedido", "quero saber o status do pedido", "pedido nao atualiza"],
    "late_delivery": ["meu pedido esta atrasado", "entrega demorando muito", "o entregador ainda nao chegou"],
    "missing_item": ["faltou um item no pedido", "veio faltando comida", "item nao veio na sacola"],
    "wrong_item": ["recebi o pedido errado", "veio outro prato", "item diferente do que pedi"],
    "refund_status": ["quando sai meu reembolso", "reembolso ainda nao caiu", "estorno demorando"],
    "coupon_not_applied": ["cupom nao funcionou", "desconto nao foi aplicado", "cupom invalido na hora de pagar"],
    "card_declined": ["cartao recusado na hora de pagar", "pagamento nao passa", "erro ao finalizar pagamento"],
    "app_problem": ["app travando na tela inicial", "nao consigo carregar o cardapio", "aplicativo lento"],
    "login_problem": ["nao consigo entrar na conta", "codigo de acesso nao chega", "senha nao funciona"],
    "address_change": ["preciso trocar o endereco", "endereco errado no pedido", "mudar local de entrega"],
    "fee_complaint": ["taxa de entrega muito alta", "cobraram taxa a mais", "valor do frete diferente"],
    "courier_behavior": ["entregador foi grosseiro", "motoboy nao respondeu", "entregador deixou na porta errada"],
}
NEW_TOPIC = ["o app fecha sozinho depois da atualizacao", "atualizei o app e agora nao abre", "versao nova do app trava na abertura"]
FILLER = ("pedido ontem hoje restaurante preciso ajuda urgente conta cobranca entrega cliente app resolver problema favor demais "
          "almoco jantar lanche pizza hamburguer pagamento valor total desde manha noite sempre quase ainda tentei varias vezes "
          "suporte atendimento resposta numero codigo promocao saldo carteira pix debito credito").split()
FILLER_START = ["", "oi", "ola", "boa noite", "bom dia"]


def expected_counts(rng: np.random.Generator, events: bool) -> pd.DataFrame:
    dates = pd.date_range(START, periods=DAYS)
    rows = []
    for r, (base, _) in REASONS.items():
        mult = np.ones(DAYS)
        if events:
            if r == "card_declined":
                mult[114:118] = 2.8
            if r == "coupon_not_applied":
                mult[92:95] = 1.7
            mult[60] *= 1.30
        level = base * WEEKDAY[dates.dayofweek] * mult
        # negative binomial: a little more variation than Poisson, as real contact counts have
        n = 25.0
        counts = rng.negative_binomial(n, n / (n + level))
        rows.append(pd.DataFrame({"date": dates, "reason": r, "contacts": counts}))
    return pd.concat(rows, ignore_index=True)


def write_text(rng: np.random.Generator, reason: str, k: int) -> list[str]:
    out = []
    for _ in range(k):
        parts = [rng.choice(FILLER_START), rng.choice(PHRASES[reason]), " ".join(rng.choice(FILLER, size=rng.integers(2, 5)))]
        out.append(" ".join(p for p in parts if p))
    return out


def generate(seed: int = 12, events: bool = True) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (daily counts by reason, tickets). Tickets about the new topic are filed under app_problem."""
    rng = np.random.default_rng(seed)
    daily = expected_counts(rng, events)
    new_by_day = np.zeros(DAYS, dtype=int)
    if events:
        for d in range(105, DAYS):
            new_by_day[d] = int(round(2 + (d - 105) * 1.9)) + int(rng.integers(0, 3))  # a few a day, then growing
        mask = daily["reason"] == "app_problem"
        daily.loc[mask, "contacts"] = daily.loc[mask, "contacts"].to_numpy() + new_by_day
    tickets = []
    for _, row in daily.iterrows():
        d = (row["date"] - START).days
        n_new = int(new_by_day[d]) if row["reason"] == "app_problem" else 0
        texts = write_text(rng, row["reason"], int(row["contacts"]) - n_new)
        texts += [f"{rng.choice(FILLER_START)} {rng.choice(NEW_TOPIC)} {' '.join(rng.choice(FILLER, size=rng.integers(2, 5)))}".strip() for _ in range(n_new)]
        tickets += [(row["date"], row["reason"], t) for t in texts]
    return daily, pd.DataFrame(tickets, columns=["date", "reason", "text"])


PLANTED = [  # (name, reason, first day, last day, kind)
    ("payment spike", "card_declined", 114, 117, "spike"),
    ("promo spike", "coupon_not_applied", 92, 94, "spike"),
    ("app crash after update", "app_problem", 105, 119, "topic"),
]
BENIGN = [("holiday", 60, 60)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=12)
    ap.add_argument("--no-events", action="store_true")
    ap.add_argument("--out", type=Path, default=Path("data"))
    a = ap.parse_args()
    a.out.mkdir(exist_ok=True)
    daily, tickets = generate(a.seed, events=not a.no_events)
    daily.to_csv(a.out / "daily_counts.csv", index=False)
    tickets.to_csv(a.out / "tickets.csv", index=False)
    print(f"wrote {len(daily)} reason-days and {len(tickets):,} tickets to {a.out}")


if __name__ == "__main__":
    main()
