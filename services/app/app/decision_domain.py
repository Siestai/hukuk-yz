"""Field of law of a decision: social security, labour law, both, or unknown (task 25b).

İbrahim's proposal (2026-11-29): an accountant asking a social security question should not
see labour-law decisions and the other way round. The rule is deterministic and fixed here, so
a change to it is a visible diff:

1. The statutes the decision cites (`related_articles[].statute`) decide first, by the mapping
   of `hukuk_models.law_domain` (shared with the question classifier, task 26b): social
   security, labour law, or both groups cited (`karma`). Other statutes say nothing.
2. With no such statute, the chamber of a Yargıtay daire decides: 10. and 21. HD are social
   security chambers, 9., 22. and 7. HD labour chambers.
3. Everything else (HGK, İBK, AYM, BAM/BİM and Danıştay chambers, other courts, no information)
   is `bilinmiyor`: a chamber number of a regional court does not mean the same field as the
   Yargıtay chamber with that number, and a decision of a joint body is not tied to one.

A search filtered to one field keeps `karma` and `bilinmiyor` decisions (search.py).
"""

from collections.abc import Iterable
from typing import Any

from app.models.common import DecisionDomain
from hukuk_models.law_domain import statutes_domain

SOCIAL_SECURITY_CHAMBERS = frozenset({"10. HD", "21. HD"})
LABOUR_CHAMBERS = frozenset({"9. HD", "22. HD", "7. HD"})


def _statute_numbers(related_articles: Iterable[dict[str, Any]] | None) -> set[int]:
    numbers: set[int] = set()
    for entry in related_articles or []:
        statute = entry.get("statute")
        if isinstance(statute, int):
            numbers.add(statute)
        elif isinstance(statute, str) and statute.isdigit():
            numbers.add(int(statute))
    return numbers


def decision_domain(
    court: str | None,
    court_level: str | None,
    chamber: str | None,
    related_articles: Iterable[dict[str, Any]] | None,
) -> DecisionDomain:
    """`court`, `court_level` as their enum labels ("yargitay", "daire"); `chamber` as
    "9. HD" ("" for none); `related_articles` as stored on the decision."""
    if (by_statute := statutes_domain(_statute_numbers(related_articles))) is not None:
        return DecisionDomain(by_statute)
    if court == "yargitay" and court_level == "daire":
        if chamber in SOCIAL_SECURITY_CHAMBERS:
            return DecisionDomain.sosyal_guvenlik
        if chamber in LABOUR_CHAMBERS:
            return DecisionDomain.is_hukuku
    return DecisionDomain.bilinmiyor
