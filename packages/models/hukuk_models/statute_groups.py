"""Which search list a law's articles are in (task 27e), shared by the knowledge base search
(`app.search`), the agent (`agent.plan`, `agent.kb`) and the statute loader's registry
(`hukuk_ingest.statutes.laws`): one registry, not three.

Rule (docs/decisions.md, 2026-12-03): a law added to the knowledge base after the core list is in
its own search list with its own quota and never enters the core statute list; a law named in the
question is searched with the full statute quota; a repealed (mülga) law is out of default search
and comes in only when the question names it or the question's date is before its repeal date.

- `statute`: the core laws (`CORE_LAWS`), the list every earlier task was measured on;
- `statute_related`: every other law, a registered one or a number not registered yet;
- `statute:<number>`: a law the question names that is not core, its own list.

`named_laws` finds the laws a text names, by number ("6098 sayılı", "506 m.70") or by name
("Türk Borçlar Kanunu"); the app reads it from the query, the agent from the question.
"""

import re
from dataclasses import dataclass
from datetime import date

STATUTE_GROUP = "statute"
STATUTE_RELATED_GROUP = "statute_related"
# The quota key (and `/kb/search` param `limit_statute_named`) of every named law's own list.
STATUTE_NAMED_QUOTA = "statute_named"
_NAMED_PREFIX = "statute:"


@dataclass(frozen=True)
class LawEntry:
    number: str
    core: bool = False
    # The day the law stopped applying as a whole; None: in force.
    repealed_on: date | None = None
    # Names a question may use, case-folded (`fold`) and without the case suffix: a name matches
    # at the start of a word and may go on with a suffix ("borçlar kanununun").
    names: tuple[str, ...] = ()


LAW_REGISTRY: tuple[LawEntry, ...] = (
    # 1475 is repealed except article 14 (kıdem tazminatı), which is in force: core, not repealed.
    LawEntry("1475", core=True),
    LawEntry("4857", core=True, names=("iş kanunu",)),
    LawEntry(
        "5510",
        core=True,
        names=("sosyal sigortalar ve genel sağlık sigortası kanunu",),
    ),
    LawEntry("6356", core=True, names=("sendikalar ve toplu iş sözleşmesi kanunu",)),
    LawEntry("7036", core=True, names=("iş mahkemeleri kanunu",)),
    # 5510 m.106/1 repealed 506 on 1.10.2008, the day 5510's main provisions took effect, except
    # articles 142, 143, ek 36, geçici 20, geçici 81 and geçici 87; the repealed rules go on
    # applying through 5510 geçici 1, 2 and 7 (analiz/2026-12-02-low-madde-arastirma.md, source
    # mevzuat.gov.tr 5510 md.106 and the L506 table). The few articles still in force come in when
    # 506 is named, as the rule of task 27e says.
    LawEntry("506", repealed_on=date(2008, 10, 1), names=("sosyal sigortalar kanunu",)),
    LawEntry("854", names=("deniz iş kanunu",)),
    LawEntry(
        "2829",
        names=(
            "sosyal güvenlik kurumlarına tabi olarak geçen hizmetlerin birleştirilmesi hakkında "
            "kanun",
            "hizmetlerin birleştirilmesi hakkında kanun",
        ),
    ),
    LawEntry("3713", names=("terörle mücadele kanunu",)),
    LawEntry("4447", names=("işsizlik sigortası kanunu",)),
    LawEntry(
        "5953",
        names=(
            "basın mesleğinde çalışanlarla çalıştıranlar arasındaki münasebetlerin tanzimi "
            "hakkında kanun",
            "basın iş kanunu",
        ),
    ),
    LawEntry("6098", names=("türk borçlar kanunu", "borçlar kanunu")),
    LawEntry("6331", names=("iş sağlığı ve güvenliği kanunu",)),
    LawEntry("6735", names=("uluslararası işgücü kanunu",)),
)
_BY_NUMBER = {law.number: law for law in LAW_REGISTRY}
CORE_LAWS: frozenset[str] = frozenset(law.number for law in LAW_REGISTRY if law.core)
# Abbreviations as written (case kept: "TBK", not "tbk" in a word).
_ABBREVIATIONS = {"TBK": "6098", "İSGK": "6331", "İşK": "4857", "STİSK": "6356"}


def law_entry(number: str) -> LawEntry:
    """The registry entry of a law; a number not registered is a related law in force."""
    return _BY_NUMBER.get(number, LawEntry(number))


def is_core(number: str) -> bool:
    return number in CORE_LAWS


def in_default_search(number: str, as_of: date | None) -> bool:
    """A repealed law is searched by default only for a day before its repeal."""
    repealed = law_entry(number).repealed_on
    return repealed is None or (as_of is not None and as_of < repealed)


def named_group(number: str) -> str:
    return f"{_NAMED_PREFIX}{number}"


def named_group_law(group: str) -> str | None:
    """The law number of a `statute:<number>` group; None for any other group."""
    return group.removeprefix(_NAMED_PREFIX) if group.startswith(_NAMED_PREFIX) else None


def statute_group(
    number: str, *, named: frozenset[str] | set[str], as_of: date | None
) -> str | None:
    """The list a law's articles are searched in: `statute` (core), `statute:<number>` (named and
    not core), `statute_related`, or None (repealed, not named, `as_of` not before the repeal)."""
    if is_core(number):
        return STATUTE_GROUP
    if number in named:
        return named_group(number)
    return STATUTE_RELATED_GROUP if in_default_search(number, as_of) else None


def fold(text: str) -> str:
    """Turkish case folding ('İ' -> 'i', 'I' -> 'ı'), so names compare as written."""
    return text.replace("İ", "i").replace("I", "ı").lower()


# A law number written as a law: "6098 sayılı", "6098 s.", "6098 SK", "506 m.70", "506 md. 60",
# "506'nın", "506 Geçici 20"; not "2020/8" (a genelge) nor a longer number.
_NUMBER_RE = re.compile(
    r"(?<![\d/.])(\d{3,4})(?![\d/])\s*(?:'\w*|’\w*)?\s*"
    r"(?:sayılı|s\.|sk\b|s\.k\.|m\.|md\.?|madde|ek\s+\d|geçici\s+\d|kanun)",
)
_NAMES = sorted(
    ((name, law.number) for law in LAW_REGISTRY for name in law.names),
    key=lambda item: -len(item[0]),
)


def _name_pattern(name: str) -> str:
    """A name as a pattern: the last "u" of "kanunu" optional (so "kanun", "kanununun" match),
    and every "i" also an "ı", the fold of an ASCII "I" typed for "İ" ("IŞ KANUNU")."""
    stem = name[:-1] if name.endswith("u") else name
    return "".join("[iı]" if c == "i" else re.escape(c) for c in stem)


_NAME_RES = [(re.compile(rf"(?<!\w){_name_pattern(name)}"), number) for name, number in _NAMES]
_ABBREVIATION_RE = re.compile(rf"(?<!\w)({'|'.join(_ABBREVIATIONS)})(?!\w)")


def named_laws(text: str) -> list[str]:
    """The laws `text` names, in order of first mention, each once. A name is matched longest
    first, so "Sosyal Sigortalar ve Genel Sağlık Sigortası Kanunu" is 5510 and not 506, and
    "Deniz İş Kanunu" is 854 and not 4857. A number is a law when it is written as one and is
    registered (a "3245 sayılı Cumhurbaşkanı Kararı" is no law of the knowledge base), or when a
    law's name follows it right away: then the number wins and the name is not matched apart
    ("5510 sayılı Sosyal Sigortalar Kanunu" is 5510, not 506 too; "818 sayılı Borçlar Kanunu" is
    818, a law not loaded, not 6098)."""
    folded = fold(text)
    found: list[tuple[int, str]] = []
    # Where a law number written as a law ends (spaces after it skipped): a name there is its name.
    numbered: dict[int, tuple[int, str]] = {}
    for m in _NUMBER_RE.finditer(folded):
        end = m.end()
        while end < len(folded) and folded[end].isspace():
            end += 1
        numbered[end] = (m.start(), m.group(1))
    taken: list[tuple[int, int]] = []
    for pattern, number in _NAME_RES:
        for m in pattern.finditer(folded):
            if any(m.start() < end and start < m.end() for start, end in taken):
                continue
            taken.append((m.start(), m.end()))
            if m.start() not in numbered:
                found.append((m.start(), number))
    names_at = {start for start, _ in taken}
    for end, (start, number) in numbered.items():
        if number in _BY_NUMBER or end in names_at:
            found.append((start, number))
    for m in _ABBREVIATION_RE.finditer(text):
        found.append((m.start(), _ABBREVIATIONS[m.group(1)]))
    return list(dict.fromkeys(number for _, number in sorted(found)))
