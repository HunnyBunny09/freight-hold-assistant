"""D&D calculator (TAR-01 v3, POL-01 v2). All arithmetic lives here, never in the model.

Import: combined demurrage + detention, clock = discharge -> empty return.
Export: empty detention, clock = empty pick-up (gate out) -> full gate-in.
Export port storage (rolled / missed vessel): gate-in -> sailing, after 4 free days.
Days are plain date differences (verified against the billed charges: 57/58 groups match).
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

STORAGE_FREE_DAYS = 4
STORAGE_RATE = {"20": 30.0, "40": 60.0}


@dataclass
class Tariff:
    carrier_code: str
    import_free: int
    export_free: int
    tier_days: int
    tier1: dict          # size -> RM/day
    tier2: dict          # size -> RM/day ("thereafter")
    source: str = "TAR-01 v3 §2-3"


def load_tariffs(rows: list[dict]) -> dict[str, Tariff]:
    """rows from ref_tariff (two rows per carrier: tier and 'thereafter')."""
    out: dict[str, Tariff] = {}
    for r in rows:
        code = r["carrier_code"]
        t = out.get(code) or Tariff(code, int(r["import_combined_free_days"]),
                                    int(r["export_empty_detention_free_days"]), 0, {}, {})
        rates = {"20": float(r["rate_20ft_RM_per_day"]), "40": float(r["rate_40ft_RM_per_day"])}
        if r["tier_days"] == "thereafter":
            t.tier2 = rates
        else:
            t.tier_days, t.tier1 = int(r["tier_days"]), rates
        out[code] = t
    return out


def tiered_amount(t: Tariff, size: str, days: int) -> float:
    if days <= 0:
        return 0.0
    first = min(days, t.tier_days)
    return first * t.tier1[size] + max(0, days - t.tier_days) * t.tier2[size]


@dataclass
class ContainerDD:
    container: str
    size: str
    clock_start: dt.date | None
    clock_end: dt.date | None
    running: bool                 # box not yet returned: counted to "today", not final
    days_used: int
    free_days: int
    chargeable_days: int
    amount: float
    split: list[dict] = field(default_factory=list)


def container_dd(t: Tariff, direction: str, c: dict, today: dt.date) -> ContainerDD:
    D = lambda x: dt.date.fromisoformat(x) if x else None  # noqa: E731
    size = str(c["size"])
    if direction == "IMPORT":
        start, end, free = D(c["discharged"]), D(c["empty_return"]), t.import_free
    else:
        start, end, free = D(c["gate_out"]), D(c["gate_in"]), t.export_free
    running = start is not None and end is None
    if start is None:
        return ContainerDD(c["container"], size, None, None, False, 0, free, 0, 0.0)
    stop = end or today
    used = (stop - start).days
    charge = max(0, used - free)
    return ContainerDD(c["container"], size, start, stop, running, used, free, charge,
                       tiered_amount(t, size, charge))


def allocate(cdd: ContainerDD, holds: list[dict], leftover_label: str, leftover_party: str) -> None:
    """POL-01 §2.2-2.3 + ASSUMPTIONS A13/A14: holds in time order, each takes
    min(hold days, chargeable days still unallocated); amount = total * days / chargeable days."""
    if cdd.chargeable_days <= 0:
        return
    remaining = cdd.chargeable_days
    for h in sorted(holds, key=lambda h: h["start"]):
        if remaining <= 0:
            break
        start = max(h["start"], cdd.clock_start)
        end = h["end"] or cdd.clock_end
        hold_days = max(0, (end - start).days)
        days = min(remaining, hold_days)
        if days > 0:
            cdd.split.append({"cause": h["cause"], "party": h["party"], "days": days,
                              "hold": f"{start.isoformat()} to {end.isoformat()} ({hold_days} days)",
                              "amount": round(cdd.amount * days / cdd.chargeable_days, 2)})
            remaining -= days
    if remaining > 0:
        cdd.split.append({"cause": leftover_label, "party": leftover_party, "days": remaining,
                          "hold": None, "amount": round(cdd.amount * remaining / cdd.chargeable_days, 2)})


def storage(size: str, gate_in: dt.date | None, sailing: dt.date | None) -> tuple[int, float]:
    if not gate_in or not sailing:
        return 0, 0.0
    days = max(0, (sailing - gate_in).days - STORAGE_FREE_DAYS)
    return days, days * STORAGE_RATE.get(str(size), 60.0)
