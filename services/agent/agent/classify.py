"""The question's type (`bilgi` | `olay`) and field of law, in two layers (task 26b, #133).

1. Code. A **case signal** makes the question `olay` whatever the model says: a first-person
   form that tells what happened or how one stands ("çıkardım", "çalıştığım", "alabilir miyim",
   "vermeliyim", "12 işçimizin"); a personal fact a former case turn of the thread gave, when
   the message continues that turn's question (task 154a). A **rule signal** makes it `bilgi`: a
   generic interrogative ("nedir", "nelerdir", "hangi", "kaç", "nasıl", "... mı") in a question
   with no case signal and no **personal trace**, in a thread whose former turn was not `olay`;
   a date counts as no trace when it is the scope of the rule, the day a general subject began
   ("3.4.2006'da işe başlayan kişi", task 154d), so earlier turns cannot make such a question
   a case; only a date that opens the sentence, is older than two years, in a question with no
   person of one's own and no time limit (154d review). The default is a rule question (task 40):
   a person's definition (age, schooling, status, "işe başlayan kişi") and the date that scopes
   the rule are no case, so the model's `somut` does not turn a question with a rule signal and
   no trace of a case; and a question the thread's relation calls `yeni` is `bilgi` by that rule
   even after an `olay` turn (the earlier case is no trace of a new question).
   A message that continues the former question, asks nothing of its own and carries no trace but
   a date or a number with its unit keeps that question's type (`code_thread`).
2. The intake model's analysis decides everything else: its scope (`genel` is `bilgi`, `somut`
   is `olay`).

A personal trace is a weaker sign of a case: a full date (task 154a: a date is often the scope of
a rule, "1.2.2006'da işe başlayan biri", "01.01.2026 tarihinden sonra"), a first-person form that
can also be something else
(a request to the assistant, "diyelim ki" before a first-person story), a story told in the past
or the progressive ("işveren bildirmiş", "işçiler greve gitti", "denetmen bordro alıyor"), a number
with a unit ("5 ay kıdem", "beş yıldır") or a singular possessive ("250 günüm"; also "5 dönem"), a
pointer to a case told before ("bu durumda", "bu örnekte"), a former `olay` turn. It never
makes a question `olay` by itself; it only keeps code from calling it `bilgi`, so that the costly
error (a case taken for a rule question gets no clarification) is left to the model, never made
by code. The signals are linguistic, few and general: no topic's words are listed here.

The scope words of a rule do not make a case: a status (4/a, memur), an employer type, an entry
year class ("1999 öncesi girenler"), a right's name. So the facts of a template picked from its
options (a branch, a status) are no personal fact; a date, a number or a text the user gave is.

The field: the template's; for the general template, the statutes the question names
(`hukuk_models.law_domain`, the mapping the decision index uses too), else the model's label.

The asked aspects (task 26d) in the same two layers: the code patterns `_ASPECTS` name what the
question asks of the rule (its conditions, its procedure, an amount, a period, a sanction, the
provision); where none is found, the intake model's list. The patterns are general question
words, never a topic's; where a word may mean the procedure, it counts as `usul`, which turns the
condition/procedure rule of the gate off (the behaviour before task 26d).
"""

import re
from datetime import date
from typing import Literal, NamedTuple

from agent.llm_schemas import ThreadRelation
from agent.topics import Topic
from hukuk_models.chat import AskedAspect, CaseFacts, QuestionType
from hukuk_models.law_domain import LawDomain, statutes_domain

Layer = Literal["code_case", "code_rule", "code_thread", "model"]


class Classified(NamedTuple):
    question_type: QuestionType
    domain: LawDomain | None
    # Who decided the type: a code signal of a case or of a rule, the former question a message
    # continues (`code_thread`), or the model's analysis.
    decided_by: Layer


class CodeSignal(NamedTuple):
    """What the code layer sees in a question: the type it decides (None: it does not) and the
    names of the signals found, for the trace and the eval."""

    question_type: QuestionType | None
    signals: tuple[str, ...]


def _norm(text: str) -> str:
    """Lower case with the Turkish i, single spaces; apostrophes kept ("4/c'ye")."""
    return " ".join(text.replace("İ", "i").replace("I", "ı").lower().split())


_V = "aeıioöuü"
_HIGH = "ıiuü"
_MONTHS = "ocak|şubat|mart|nisan|mayıs|haziran|temmuz|ağustos|eylül|ekim|kasım|aralık"
_SPELLED = (
    "iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|yirmi|otuz|kırk|elli|altmış|yetmiş|seksen|doksan|yüz"
)
# Where a clause ends: a punctuation mark, the end of the text, or a conjunction after the verb.
_CLAUSE_END = r"(?=\s*(?:[.,;:!?]|$|\s(?:ve|ama|fakat|ancak|sonra|sonrasında)\b))"

# Case signals: each one alone makes the question `olay`.
_CASE = {
    # First person past at the end of a clause: "çıkardım,", "istifa ettim ama", "çalıştık."
    "first_person_past": re.compile(rf"\w+[dt][{_HIGH}][mk]{_CLAUSE_END}"),
    # A participle of one's own: "çalıştığım işyeri", "aldığımız ücret".
    "first_person_participle": re.compile(rf"\w+[dt][{_HIGH}]ğ[{_HIGH}]m"),
    # A question about oneself: "alabilir miyim", "zorunda mıyız".
    "first_person_question": re.compile(rf"(?<!\w)m[{_HIGH}]y[{_HIGH}][mz](?!\w)"),
    # One's own obligation: "vermeliyim", "ödemeliyiz", "yapmam lazım", "vermemiz gerekir".
    "first_person_need": re.compile(
        rf"\w+m[ae]l[{_HIGH}]y[{_HIGH}][mz](?!\w)"
        rf"|\w+m[ae]m(?:[{_HIGH}]z)?\s+(?:lazım|gerek)"
    ),
    # A number of our own: "12 işçimizin", "3 şubemiz". The plural possessive; the singular one
    # ("250 günüm") is a trace, since nouns end so too ("5 dönem", "2 durumda").
    "own_number": re.compile(
        rf"(?<![\w.,/])\d+\s+\w\w+?(?:[{_HIGH}]m|(?<=[{_V}])m)[{_HIGH}]z"
        rf"(?:[{_HIGH}]n|[{_HIGH}]|[ae]|d[ae]n?)?(?!\w)"
    ),
}
# A story told as a supposition ("diyelim ki ... verdim", "farz edelim"): its first-person forms
# are a trace, not a case signal.
_SUPPOSED = re.compile(r"diyelim|varsayalım|farz ed|düşünelim|(?<!\w)düşün(?!\w)|varsayımıyla")

# A full date: "10.10.2026", "2026-03-15", "3 Mart 2026".
_DATE = re.compile(
    rf"(?<![\d.])\d{{1,2}}\s*[./-]\s*\d{{1,2}}\s*[./-]\s*\d{{4}}(?!\d)"
    rf"|(?<!\d)\d{{4}}-\d{{1,2}}-\d{{1,2}}(?!\d)"
    rf"|(?<!\d)\d{{1,2}}\s+(?:{_MONTHS})\s+\d{{4}}(?!\d)"
)

# Personal traces: none makes a case, each keeps code from calling the question `bilgi`.
_TRACE = {
    # A full date: the day of an event, or the scope of a rule ("2006'da işe başlayan biri",
    # "01.01.2026 tarihinden sonra"); which one, the model's analysis says (task 154a).
    "date": _DATE,
    # Any first- or second-person form or pronoun, also in a request to the assistant ("sorayım",
    # "istiyorum", "ben", "bize"), and a word ending like a first-person possessive ("kazancım";
    # nouns such as "ölüm", "durum" end so too, which only costs code a decision).
    "first_person": re.compile(
        rf"(?<!\w)(?:ben|beni|bana|benim|bende|biz|bizi|bize|bizim|bizde"
        rf"|sen|seni|sana|senin|siz|sizi|size|sizin)(?!\w)"
        rf"|\w(?:yorum|yoruz)(?!\w)"
        rf"|\w[^{_V}\W\d][{_HIGH}]m(?!\w)"
        rf"|\w[{_V}]y[{_V}]m(?!\w)"
        rf"|\w(?:[{_HIGH}]m[{_HIGH}]z|m[{_HIGH}]z)(?:[{_V}]n?|d[ae]n?|l[ae])?(?!\w)"
        rf"|\w[dt][{_HIGH}][mk](?!\w)"
        rf"|\w+(?:s[ae]k|s[ae]m)(?!\w)"
        rf"|\w+(?:[ae]c[ae]ğ[{_HIGH}]m|[ae]c[ae]ğ[{_HIGH}]z)(?!\w)"
    ),
    # A story in the past or the progressive: "bildirmiş", "gitti.", "alıyor".
    "narrative": re.compile(
        rf"\w+m[{_HIGH}]ş(?:t[{_HIGH}]r)?{_CLAUSE_END}|\w+m[{_HIGH}]şt[{_HIGH}]r(?!\w)"
        rf"|\w+[dt][{_HIGH}]{_CLAUSE_END}"
        rf"|\w+(?:yor|yordu|yormuş)(?:lar)?(?!\w)"
    ),
    # A number of one's own, or a noun that ends like one: "250 günüm", "5 dönem", "2 durumda".
    "own_number": re.compile(
        rf"(?<![\w.,/])\d+\s+\w\w+?(?:[{_HIGH}]m|(?<=[{_V}])m)"
        rf"(?:[{_HIGH}]n|[{_HIGH}]|[ae]|d[ae]n?)?(?!\w)"
    ),
    # A number with a unit: "5 ay kıdem", "28 günlük", "100 çalışan", "50 bin tl", also spelled
    # ("beş yıldır"; not "bir", which is the indefinite article too: "bir işçi").
    "number_unit": re.compile(
        rf"(?:(?<![\w./])\d+\s*|(?<!\w)(?:{_SPELLED})\s+)"
        r"(?:gün|hafta|ay|yıl|saat|tl|lira|bin|milyon|kişi|işçi|çalışan)"
    ),
    # A pointer to a case told before: "bu durumda", "bu örnekte", "söz konusu işçi".
    "deixis": re.compile(
        r"(?<!\w)(?:bu|şu|söz konusu)\s+(?:durum|örnek|olay|kişi|işçi|işveren|işyeri|çalışan)"
    ),
}

# A date that is the scope of a rule, not the day of a case (task 154d, made conservative in the
# 154d review): the date of a beginning told of a general subject by a participle, "3.4.2006'da
# işe başlayan kişi", "1.2.2006'da işe giren bir sigortalı", "1.1.2010'da 4/c'ye geçen memur".
# The date opens the text or a clause (no noun before it: "Babam 1.2.2006'da ..." is a person's
# case); between the date and the participle stand at most a locative ("da", "tarihinde"),
# "ilk kez/defa" and one dative complement ("işe"); "geçen" counts only after a status
# ("4/c'ye geçen"), never "geçiren" (an accident). The verbs of a beginning (start, entry,
# insurance, registration, appointment, transition) and the general subjects are general words,
# no topic's.
_SCOPE_OPEN = re.compile(r"(?:^|[.!?;:,]\s*)$")
_SCOPE_TAIL = re.compile(
    r"\S*(?:\s+(?:d[ae]|t[ae]|tarihinde))?(?:\s+ilk\s+(?:kez|defa))?"
    r"(?:\s+\d/[abc]['’]?y[ae]\s+geçen"
    r"|(?:\s+\S+[ae])?\s+(?:başlayan|giren|tescil\s+edilen|atanan|sigortalı\s+olan))"
    r"\s+(?:bir\s+)?(?:kişi|kimse|biri|işçi|sigortalı|çalışan|memur)\w*(?!\S)"
)
# A person of one's own or of someone's family anywhere in the question ("Babam", "annemin",
# "oğlumun", "eşimin", "işçim"): the date may be that person's case, the model decides. A kin word
# with any ending, or a word ending in a first-person possessive after a consonant (the nouns
# that end so too, "rejim", only cost code a decision).
_OWN_PERSON = re.compile(
    r"(?<!\w)(?:baba|anne|ana[mns]|eş[iy]|eşl|oğ[lu]|kız[ıl]|kardeş|abla|abi|ağabey|amca|dayı"
    r"|teyze|hala|dede|nine|torun|yeğen|arkadaş|komşu|müvekkil)\w*"
    rf"|\w[^{_V}\W\d][{_HIGH}]m(?:[{_HIGH}]n|[ae]|[{_HIGH}]|d[ae]n?|l[ae])?(?!\w)"
)
# A question naming a time limit ("deneme süresi", "ihbar süresi", "30 gün içinde"): the answer
# depends on how much of it has run, so a date in it may be a case's.
_TIME_LIMIT = re.compile(r"süre\w*|(?<!\w)içinde(?!\w)|zamanaşım\w*|hak\s+düşürücü|(?<!\w)en\s+geç")
# A date within this many years of today may be a case's day ("5.10.2026'da işe giren bir işçi
# deneme süresinde mi?"): the model decides.
SCOPE_DATE_MIN_AGE_YEARS = 2

# Rule signals: a generic interrogative. "... mı" is the bare particle, also "mıdır"; a
# person-marked particle ("miyim", "mısın") is not one.
_RULE = re.compile(
    r"(?<!\w)(?:nedir|nelerdir|neler|nasıl|hangi\w*|kaç\w*|ne kadar\w*|ne zaman\w*"
    r"|ne olur|ne gibi|neden|niçin)(?!\w)"
    rf"|(?<!\w)m[{_HIGH}](?:d[{_HIGH}]r)?(?!\w)"
)


# A question of the message's own, beyond the generic interrogatives of `_RULE`: a question mark,
# a person-marked question particle ("miyim", "mısınız"), a request to the assistant ("açıkla").
_PARTICLE = re.compile(rf"(?<!\w)m[{_HIGH}](?:y[{_HIGH}][mz]|s[{_HIGH}]n(?:[{_HIGH}]z)?)(?!\w)")
_REQUEST = re.compile(r"(?<!\w)(?:açıkla|anlat|söyle|belirt|hesapla|değerlendir|yorumla)\w*")
# A message that only gives facts is short: a date, a number or a status with its label.
FACT_ONLY_WORDS = 6


def _found(patterns: dict[str, re.Pattern[str]], text: str) -> list[str]:
    return [name for name, pattern in patterns.items() if pattern.search(text)]


def _date_of(found: str) -> date | None:
    """The day a `_DATE` match names (None: not a valid day)."""
    if month := re.search(_MONTHS, found):
        day, year = re.findall(r"\d+", found)
        numbers = [int(year), _MONTHS.split("|").index(month.group()) + 1, int(day)]
    else:
        numbers = [int(n) for n in re.findall(r"\d+", found)]
        if numbers[0] < 1000:  # "3.4.2006": day first; "2006-04-03": year first
            numbers.reverse()
    try:
        return date(numbers[0], numbers[1], numbers[2])
    except ValueError:
        return None


def _scope_dates_only(text: str, today: date) -> bool:
    """Every full date of `text` (normalized) is a scope date: it opens the text or a clause and
    the beginning of a general subject follows it (`_SCOPE_TAIL`), it lies at least
    `SCOPE_DATE_MIN_AGE_YEARS` before `today`, and the question names no person of one's own
    (`_OWN_PERSON`) and no time limit (`_TIME_LIMIT`). In doubt the model decides."""
    if _OWN_PERSON.search(text) or _TIME_LIMIT.search(text):
        return False
    latest = date(today.year - SCOPE_DATE_MIN_AGE_YEARS, today.month, min(today.day, 28))
    for m in _DATE.finditer(text):
        day = _date_of(m.group())
        if (
            day is None
            or day > latest
            or not _SCOPE_OPEN.search(text[: m.start()])
            or not _SCOPE_TAIL.match(text, m.end())
        ):
            return False
    return True


def code_signal(question: str, today: date | None = None) -> CodeSignal:
    """The type the code layer decides for `question` alone (no thread): `olay` on a case signal,
    `bilgi` on a rule signal with no case signal and no personal trace but scope dates (task
    154d; `today`, default the system's, tells how old a date is), else None."""
    text = _norm(question)
    case = _found(_CASE, text)
    if case and _SUPPOSED.search(text):
        # A first-person story told as a supposition is a trace.
        return CodeSignal(None, ("supposed",))
    if case:
        return CodeSignal("olay", tuple(case))
    traces = _found(_TRACE, text)
    if traces == ["date"] and _RULE.search(text) and _scope_dates_only(text, today or date.today()):
        # The only trace is the scope of the rule (task 154d): a rule question, first or after a
        # rule turn, whatever the thread's earlier context made the model think.
        return CodeSignal("bilgi", ("interrogative", "scope_date"))
    if traces:
        return CodeSignal(None, tuple(traces))
    if _RULE.search(text):
        return CodeSignal("bilgi", ("interrogative",))
    return CodeSignal(None, ())


# A question about when something can still happen (task 154d): a "when" word ("ne zaman",
# "hangi tarihte", "en erken", "en geç") followed in the same clause by a verb in the potential
# mood ("ayrılabilirim", "başvurabilir", "emekli olabilir miyim"): that verb is the event asked
# about.
_WHEN_AHEAD = re.compile(
    r"(?<!\w)(?:ne zaman|hangi tarih\w*|en erken|en geç)(?!\w)[^.,;:!?]*?\w[ae]bil(?:ir|ece|me)"
)
# A beginning told in the first person ("işe başladım", "1.2.2006'da işe girdim", "sigortalı
# oldum"): the scope of the rule, never the event a template dates (a termination, an accident,
# a notification, a strike...), so it is no past event of the question (154d review).
_BEGINNING_PAST = re.compile(
    rf"(?<!\w)(?:başla|gir|sigortalı\s+ol|tescil\s+edil|atan)[dt][{_HIGH}][mk](?!\w)"
)
# A past event anywhere in the message (154d review): a story in the past (`_TRACE` narrative),
# a first-person or plural past ("çıkarıldım", "geçirdik", "yaptılar"), a past participle
# ("yaptığı", "çıkardığım"), a time word of the past ("dün", "geçen hafta", "3 gün önce") or a
# full date that is no beginning.
_PAST_EVENT = re.compile(
    rf"\w[dt][{_HIGH}](?:[mk]|n[{_HIGH}]z|l[ae]r)(?!\w)"
    rf"|\w[dt][{_HIGH}]ğ[{_HIGH}]"
    r"|(?<!\w)(?:dün|evvelsi|geçen\s+(?:gün|hafta|ay|yıl)|önce|geçenlerde)(?!\w)"
)


def asks_when_ahead(question: str) -> bool:
    """`question` asks when something can happen ("hangi tarihte emekli olabilirim") and tells no
    past event: the date of the event asked about lies ahead, it is what is asked, never a fact
    to ask (task 154d). A past event ("İşten çıkarıldım, en geç ne zaman dava açabilirim?",
    "devamsızlık yaptı", "kaza geçirdim") starts a time limit whose start date the template asks:
    then False (154d review). The guard only saves a question; in doubt it is False."""
    text = _norm(question)
    if not _WHEN_AHEAD.search(text):
        return False
    rest = _BEGINNING_PAST.sub(" ", text)
    beginning_dates = {
        m.start() for m in _DATE.finditer(text) if _BEGINNING_DATE.match(text, m.end())
    }
    return not (
        _TRACE["narrative"].search(rest)
        or _PAST_EVENT.search(rest)
        or any(m.start() not in beginning_dates for m in _DATE.finditer(text))
    )


# A date followed by a beginning in the first person ("1.2.2006'da işe başladım").
_BEGINNING_DATE = re.compile(
    rf"\S*(?:\s+(?:d[ae]|t[ae]|tarihinde))?(?:\s+\S+)?\s+{_BEGINNING_PAST.pattern}"
)


def asks_of_its_own(message: str) -> bool:
    """`message` asks something itself: a question mark, an interrogative, a question particle
    or a request to the assistant."""
    text = _norm(message)
    return "?" in text or any(p.search(text) for p in (_RULE, _PARTICLE, _REQUEST))


# The traces a message that only gives a fact may carry and still keep the former question's
# type: a date or a number with its unit. A first-person, possessive or narrative trace tells
# (part of) a case, which the model judges (task 154a review).
FACT_TRACES = frozenset({"date", "number_unit"})


def gives_facts_only(message: str) -> bool:
    """`message` asks nothing of its own and only gives facts: at most `FACT_ONLY_WORDS` words,
    with a full date or a number with its unit in them ("Olay tarihi 01.12.2026", "3 yıl"). A
    bare number is no such fact: a year or a statute's number names a question's subject ("2026
    asgari ücret tutarı", "4447 sayılı Kanun"). Right after a turn, such a message continues that
    turn's question, whatever the model says (task 154a)."""
    text = _norm(message)
    return (
        not asks_of_its_own(message)
        and 0 < len(text.split()) <= FACT_ONLY_WORDS
        and any(_TRACE[name].search(text) for name in FACT_TRACES)
    )


def personal_facts(topic: Topic, facts: CaseFacts | None) -> list[str]:
    """The keys of the facts of `facts` that tell a person's case: given (known or said not to
    apply) and not picked from the template's options. An option is the scope of the rule (a
    branch, a status), not a fact of a case; an event date always is one."""
    if facts is None:
        return []
    found = [
        f.key
        for f in facts.facts
        if f.status != "unknown" and not ((tf := topic.fact(f.key)) is not None and tf.choices)
    ]
    return [*found, *(["event_date"] if facts.event_date is not None else [])]


_STATUTE_NUMBER = re.compile(r"(?<![\d./,])(\d{3,4})(?![\d]|[./,]\d)")


def statute_numbers(question: str) -> set[int]:
    """The three- or four-digit numbers the question names that could be a statute's."""
    return {int(n) for n in _STATUTE_NUMBER.findall(question)}


def classify(
    question: str,
    *,
    model_type: QuestionType,
    model_domain: LawDomain | None,
    topic: Topic,
    earlier: CaseFacts | None,
    earlier_topic: Topic | None,
    earlier_type: QuestionType | None,
    general: bool,
    relation: ThreadRelation | None = None,
    today: date | None = None,
) -> Classified:
    """The question's type and field. `earlier`: the facts the thread held before this message,
    given in the template `earlier_topic`; `earlier_type`: the type of the thread's former turn
    (None: there is none); `general`: `topic` is the general template, which has no field of its
    own; `relation`: the message's relation to the former question, after the code guard (task
    154a; None: not known, and the earlier facts count as before). `model_type`: the type of the
    model's analysis (`IntakeOutput.question_type`); `today`: the day a date's age is told from
    (`code_signal`)."""
    signal = code_signal(question, today)
    domain = domain_of(question, topic, model_domain, general)
    # A new question of its own is judged alone: the facts of another question tell nothing of it.
    # The facts given to a rule question (a `bilgi` turn) are its scope or its applicable date,
    # not a case (task 154a).
    if (
        relation != "yeni"
        and earlier_type != "bilgi"
        and earlier_topic is not None
        and personal_facts(earlier_topic, earlier)
    ):
        return Classified("olay", domain, "code_case")
    if signal.question_type == "olay":
        return Classified("olay", domain, "code_case")
    # A message that continues the former question, asks nothing itself and only gives a date or
    # a number with its unit: the former question is answered again, as what it was. Any other
    # trace (a first-person or possessive form, a story) may tell a case, and the model decides,
    # as before task 154a: code never takes a case for a rule question.
    if (
        relation == "devam"
        and earlier_type is not None
        and not asks_of_its_own(question)
        and signal.signals
        and set(signal.signals) <= FACT_TRACES
    ):
        return Classified(earlier_type, domain, "code_thread")
    # A former `olay` turn is a trace: its case may rest on options alone ("4/a'lıyım, kadınım"),
    # which are no personal fact, so a follow-up ("Kaç gün prim gerekir?") is left to the model.
    # Not for a question that is new (task 40): it has its own subject, so the earlier case
    # tells nothing of it, and a rule question with no trace of a case is `bilgi` whatever the
    # model's scope says.
    if signal.question_type == "bilgi" and (earlier_type != "olay" or relation == "yeni"):
        return Classified("bilgi", domain, "code_rule")
    return Classified(model_type, domain, "model")


def domain_of(
    question: str, topic: Topic, model_domain: LawDomain | None, general: bool
) -> LawDomain | None:
    """The template's field; for the general template the field of the statutes the question
    names, else the model's label."""
    if not general and topic.domain is not None:
        return topic.domain
    return statutes_domain(statute_numbers(question)) or model_domain


# What a question asks of the rule (task 26d). Each pattern starts a word, so a stem takes
# Turkish suffixes. "başvuru şartı" and "başvuru süresi" ask a condition and a period, not the
# procedure; "süreli" ("kısmi süreli", "belirli süreli") is the scope of a contract, no period.
# Strong patterns name their aspect on their own.
_ASPECTS: dict[AskedAspect, re.Pattern[str]] = {
    "kosul": re.compile(
        r"(?<!\w)(?:şart\w*|koşul\w*|hak\s+kazan\w*|hak\s+ed\w*|hakkı\s+(?:var|doğ|ol)\w*"
        r"|kimler\w*|hangi\s+(?:hal|durum)\w*|yararlan\w*|faydalan\w*)"
    ),
    "usul": re.compile(
        r"(?<!\w)(?:başvur\w*(?!\w)(?!\s+(?:şart|koşul|süre))|nereye|usul\w*|prosedür\w*"
        r"|dilekçe\w*|hangi\s+(?:belge|merci|kurum)\w*|belgeler\w*"
        r"|nasıl\s+(?:yapıl|bildiril|veril|talep|isten|kullanıl|alın|başvur)\w*)"
    ),
    "tutar": re.compile(
        r"(?<!\w)(?:tutar\w*|miktar\w*|hesapla\w*|hesabı\w*|kaç\s+(?:tl|lira|maaş))"
    ),
    "sure": re.compile(
        r"(?<!\w)(?:süre(?:si|sı|ler|leri\w*|sin\w*|nin|de|den|ye)?(?!\w)"
        r"|zamanaşım\w*|hak\s+düşürücü|en\s+geç|önel\w*|kaç\s+(?:gün|hafta|ay|yıl)\s+içinde)"
    ),
    "yaptirim": re.compile(
        r"(?<!\w)(?:ceza\w*|yaptırım\w*|müeyyide\w*|\w+(?:me|ma)menin|\w+(?:me|ma)manın)"
    ),
    # A comparison: "farkı nedir", "arasındaki farklar", "karşılaştırınız". "farklı" ("farklı
    # işyerlerinde") is no comparison.
    "karsilastirma": re.compile(
        r"(?<!\w)(?:fark(?:ı|lar|ları|larını|lılık\w*)(?!\w)|karşılaştır\w*|kıyasla\w*)"
    ),
    "dayanak": re.compile(
        r"(?<!\w)(?:dayana[kğ]\w*|kaynağ\w*|mevzuat\w*|yasal\s+düzenleme\w*"
        r"|hangi\s+(?:madde|kanun|hüküm|genelge|yönetmelik)\w*)"
    ),
}

# Weak patterns (review of 26d): words that often ask a condition in other words ("Ne zaman
# emekli olabilirim?", "ne kadar prim günü gerekir?") or name the act a sanction is about ("hangi
# işlemler ... cezası"). They count only when no strong pattern matches and the model names no
# aspect; otherwise the model's list decides.
_WEAK_ASPECTS: dict[AskedAspect, re.Pattern[str]] = {
    "usul": re.compile(r"(?<!\w)işlem\w*"),
    "tutar": re.compile(r"(?<!\w)ne\s+kadar(?!\s+(?:süre|sür|zaman|gün|hafta|ay|yıl))"),
    "sure": re.compile(r"(?<!\w)(?:ne\s+zaman\w*|ne\s+kadar\s+(?:sür|zaman)\w*)"),
}

AspectLayer = Literal["code", "model", "code_weak", "none"]


class Aspects(NamedTuple):
    aspects: list[AskedAspect]
    # Who named them: the strong code patterns, the model's list, the weak code patterns, or
    # neither (no aspect).
    decided_by: AspectLayer


def _aspects_in(patterns: dict[AskedAspect, re.Pattern[str]], question: str) -> list[AskedAspect]:
    text = _norm(question)
    found = [(m.start(), a) for a, p in patterns.items() if (m := p.search(text)) is not None]
    return [a for _, a in sorted(found)]


def code_aspects(question: str) -> list[AskedAspect]:
    """The aspects the strong code patterns find in `question`, in the order it names them."""
    return _aspects_in(_ASPECTS, question)


def weak_aspects(question: str) -> list[AskedAspect]:
    """The aspects the weak code patterns find in `question`, in the order it names them."""
    return _aspects_in(_WEAK_ASPECTS, question)


def asked_aspects(question: str, model_aspects: list[AskedAspect]) -> Aspects:
    """The aspects of the question, by precedence: the strong code patterns, the model's list, the
    weak code patterns. No default: with none of them, the list is empty and no aspect rule
    applies."""
    if found := code_aspects(question):
        return Aspects(found, "code")
    if model_aspects:
        return Aspects(list(model_aspects), "model")
    if weak := weak_aspects(question):
        return Aspects(weak, "code_weak")
    return Aspects([], "none")
