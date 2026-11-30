"""The field of law a statute belongs to (task 25b, task 26b): one mapping, shared by the decision
index (`app.decision_domain`) and the question classifier (`agent.classify`), so that a decision
and a question that name the same statute fall into the same field.

- social security: 5510, 506, 1479, 2925, 2926, 4447, 5502;
- labour law: 4857, 1475, 6356, 7036, 2821, 2822, 5521;
- both groups named: `karma`.

Other statutes (6098, 818, 6100, ...) say nothing: they appear in both fields.
"""

from collections.abc import Iterable
from typing import Literal

# The field of law of a question (and of a template): labour law, social security, or both.
LawDomain = Literal["is_hukuku", "sosyal_guvenlik", "karma"]

SOCIAL_SECURITY_STATUTES = frozenset({5510, 506, 1479, 2925, 2926, 4447, 5502})
LABOUR_STATUTES = frozenset({4857, 1475, 6356, 7036, 2821, 2822, 5521})


def statutes_domain(numbers: Iterable[int]) -> LawDomain | None:
    """The field the statute numbers point to; None when none of them belongs to a field."""
    found = set(numbers)
    social = bool(found & SOCIAL_SECURITY_STATUTES)
    labour = bool(found & LABOUR_STATUTES)
    if social and labour:
        return "karma"
    if social:
        return "sosyal_guvenlik"
    if labour:
        return "is_hukuku"
    return None
