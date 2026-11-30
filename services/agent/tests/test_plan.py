"""The plan: what the topic requires to be read, and how a free search is asked (task 25c)."""

from datetime import date

import pytest

from agent.plan import make_plan
from agent.topics import get_topic
from hukuk_models.chat import CaseFacts, QuestionType
from hukuk_models.law_domain import LawDomain

TODAY = date(2026, 11, 29)
EMPTY = CaseFacts(title="Soru", facts=[])


@pytest.mark.parametrize(
    ("topic", "question_type", "question_domain", "decisions", "domain"),
    [
        # A labour template's decisions are searched in labour law (task 26b: every template
        # names its field); a bilgi question reads one decision, as a rule question did.
        ("ise_iade", "olay", None, 2, "is_hukuku"),
        ("ise_iade", "bilgi", None, 1, "is_hukuku"),
        ("olum_yaslilik_aylik", "olay", None, 1, "sosyal_guvenlik"),
        ("sgk_bildirim_prim", "bilgi", None, 1, "sosyal_guvenlik"),
        # A mixed field limits no decision search.
        ("ucret_turu", "olay", None, 2, None),
        # The general template takes the question's field.
        ("genel", "olay", "sosyal_guvenlik", 1, "sosyal_guvenlik"),
        ("genel", "olay", "is_hukuku", 2, "is_hukuku"),
        ("genel", "olay", None, 2, None),
    ],
)
def test_the_decision_quota_is_one_for_a_bilgi_question_and_a_social_security_question(
    topic: str,
    question_type: QuestionType,
    question_domain: LawDomain | None,
    decisions: int,
    domain: str | None,
) -> None:
    plan = make_plan(
        get_topic(topic),
        "soru",
        EMPTY,
        TODAY,
        question_type=question_type,
        domain=question_domain,
    )

    assert plan.quotas == {"statute": 3, "admin_act": 3, "decision": decisions}
    assert plan.domain == domain


def test_the_death_and_old_age_template_reads_5510_m28() -> None:
    plan = make_plan(get_topic("olum_yaslilik_aylik"), "soru", EMPTY, TODAY)

    assert "5510 m.28" in [r.ref for r in plan.must_read]
