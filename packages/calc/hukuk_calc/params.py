"""The parameter table (`params.toml`): each value with its period and source (md. 25). A period
the table has no row for is unknown: the lookups return None, never a guess."""

import tomllib
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path

TABLE = Path(__file__).with_name("params.toml")


@dataclass(frozen=True)
class Param:
    """A value that holds from `valid_from` to `valid_to` (inclusive; None: until replaced)."""

    value: Decimal
    valid_from: date
    valid_to: date | None
    source: str

    def holds_on(self, day: date) -> bool:
        return self.valid_from <= day and (self.valid_to is None or day <= self.valid_to)


@cache
def _rows(table: str, field: str) -> tuple[Param, ...]:
    with TABLE.open("rb") as f:
        data = tomllib.load(f)
    return tuple(
        Param(Decimal(row[field]), row["valid_from"], row.get("valid_to"), row["source"])
        for row in data.get(table, [])
    )


def _on(table: str, field: str, day: date) -> Param | None:
    return next((p for p in _rows(table, field) if p.holds_on(day)), None)


def kidem_tavani(day: date) -> Param | None:
    """The severance ceiling of the termination date `day`; None: no verified row for it."""
    return _on("kidem_tavani", "amount", day)


def damga_vergisi_orani(day: date) -> Param | None:
    """The stamp-duty rate on payments of `day`; None: no verified row for it."""
    return _on("damga_vergisi", "rate", day)
