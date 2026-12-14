"""The parameter table (`params.toml`): each value with its period and source (md. 25). A period
the table has no row for is unknown: the lookups return None, never a guess."""

import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

TABLE = Path(__file__).with_name("params.toml")


@dataclass(frozen=True)
class Param:
    """A value that holds from `valid_from` to `valid_to` (inclusive; None: until replaced)."""

    value: Decimal
    valid_from: date
    valid_to: date | None
    source: str
    # True: an official künye is written in `source`; False: the value stands on one source
    # (the oracle workbook) and `source_status` says what is missing.
    verified: bool
    source_status: str
    note: str = ""

    def holds_on(self, day: date) -> bool:
        return self.valid_from <= day and (self.valid_to is None or day <= self.valid_to)


def load_rows(rows: Sequence[Mapping[str, Any]], field: str, table: str = "") -> tuple[Param, ...]:
    """The rows of one parameter as `Param`s sorted by `valid_from`. ValueError: a period that
    ends before it starts, or two periods that overlap (a day would have two values). A gap
    between periods is allowed: those days are unknown."""
    params = sorted(
        (
            Param(
                Decimal(row[field]),
                row["valid_from"],
                row.get("valid_to"),
                row["source"],
                row["verified"],
                row["source_status"],
                row.get("note", ""),
            )
            for row in rows
        ),
        key=lambda p: p.valid_from,
    )
    for p in params:
        if p.valid_to is not None and p.valid_to < p.valid_from:
            raise ValueError(f"{table}: period {p.valid_from} - {p.valid_to} ends before it starts")
    for before, after in zip(params, params[1:], strict=False):
        if before.valid_to is None or before.valid_to >= after.valid_from:
            raise ValueError(
                f"{table}: periods overlap at {after.valid_from} "
                f"(the earlier one runs to {before.valid_to or 'open end'})"
            )
    return tuple(params)


def lookup(params: Sequence[Param], day: date) -> Param | None:
    """The row that holds on `day`; None: a day no row covers."""
    return next((p for p in params if p.holds_on(day)), None)


@cache
def _rows(table: str, field: str) -> tuple[Param, ...]:
    with TABLE.open("rb") as f:
        data = tomllib.load(f)
    return load_rows(data.get(table, []), field, table)


def kidem_tavani(day: date) -> Param | None:
    """The severance ceiling of the termination date `day`; None: no row for it."""
    return lookup(_rows("kidem_tavani", "amount"), day)


def damga_vergisi_orani(day: date) -> Param | None:
    """The stamp-duty rate on payments of `day`; None: no row for it."""
    return lookup(_rows("damga_vergisi", "rate"), day)
