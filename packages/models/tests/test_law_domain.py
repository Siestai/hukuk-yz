"""The statute → field mapping shared by the decision index and the question classifier."""

import pytest

from hukuk_models.law_domain import LABOUR_STATUTES, SOCIAL_SECURITY_STATUTES, statutes_domain


@pytest.mark.parametrize(
    ("numbers", "expected"),
    [
        ({5510}, "sosyal_guvenlik"),
        ({506, 6098}, "sosyal_guvenlik"),
        ({4857}, "is_hukuku"),
        ({1475, 5510}, "karma"),
        ({6098, 2008}, None),
        (set(), None),
    ],
)
def test_the_field_of_the_statutes_named(numbers: set[int], expected: str | None) -> None:
    assert statutes_domain(numbers) == expected


def test_no_statute_is_in_both_fields() -> None:
    assert not SOCIAL_SECURITY_STATUTES & LABOUR_STATUTES
