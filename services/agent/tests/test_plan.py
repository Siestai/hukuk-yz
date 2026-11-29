"""The plan: what the topic requires to be read, and how a free search is asked (task 25c)."""

from datetime import date

import pytest

from agent.plan import make_plan
from agent.topics import get_topic
from hukuk_models.chat import CaseFacts

TODAY = date(2026, 11, 29)
EMPTY = CaseFacts(title="Soru", facts=[])


@pytest.mark.parametrize(
    ("topic", "rule_question", "decisions", "domain"),
    [
        ("ise_iade", False, 2, None),
        ("ise_iade", True, 1, None),
        ("olum_yaslilik_aylik", False, 1, "sosyal_guvenlik"),
        ("sgk_bildirim_prim", True, 1, "sosyal_guvenlik"),
    ],
)
def test_the_decision_quota_is_one_for_a_rule_question_and_a_social_security_topic(
    topic: str, rule_question: bool, decisions: int, domain: str | None
) -> None:
    plan = make_plan(get_topic(topic), "soru", EMPTY, TODAY, rule_question=rule_question)

    assert plan.quotas == {"statute": 3, "admin_act": 3, "decision": decisions}
    assert plan.domain == domain


def test_the_death_and_old_age_template_reads_5510_m28() -> None:
    plan = make_plan(get_topic("olum_yaslilik_aylik"), "soru", EMPTY, TODAY)

    assert "5510 m.28" in [r.ref for r in plan.must_read]
