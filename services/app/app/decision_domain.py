"""Field of law of a decision: social security, labour law, both, or unknown (task 25b).

İbrahim's proposal (2026-11-29): an accountant asking a social security question should not
see labour-law decisions and the other way round. The rule is deterministic and fixed here, so
a change to it is a visible diff:

1. The statutes the decision cites (`related_articles[].statute`) decide first:
   - social security: 5510, 506, 1479, 2925, 2926, 4447, 5502;
   - labour law: 4857, 1475, 6356, 7036, 2821, 2822, 5521;
   - both groups cited: `karma`.
   Other statutes (6098, 818, 6100, ...) say nothing: they appear in decisions of both fields.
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

SOCIAL_SECURITY_STATUTES = frozenset({5510, 506, 1479, 2925, 2926, 4447, 5502})
LABOUR_STATUTES = frozenset({4857, 1475, 6356, 7036, 2821, 2822, 5521})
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
    numbers = _statute_numbers(related_articles)
    social = bool(numbers & SOCIAL_SECURITY_STATUTES)
    labour = bool(numbers & LABOUR_STATUTES)
    if social and labour:
        return DecisionDomain.karma
    if social:
        return DecisionDomain.sosyal_guvenlik
    if labour:
        return DecisionDomain.is_hukuku
    if court == "yargitay" and court_level == "daire":
        if chamber in SOCIAL_SECURITY_CHAMBERS:
            return DecisionDomain.sosyal_guvenlik
        if chamber in LABOUR_CHAMBERS:
            return DecisionDomain.is_hukuku
    return DecisionDomain.bilinmiyor
