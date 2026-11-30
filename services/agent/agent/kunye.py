"""The künye strings of the topic templates ("4857 m.18", "2020/8 m.2.6.2.5",
"9. HD E.2016/28920 K.2017/17860"): which knowledge base record each one names.

A künye that is not in the form of its category names no record. It is never searched as free
text: the reader reports it as a missing source instead (md. 25).
"""

import re
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from agent.topics import SourceRef

_STATUTE = re.compile(r"(\d+) m\.(\S.*)")
# The section is a numbered heading ("m.2.6.2.5", "m.K2-B3-2.1.1") or the opening ("Giriş").
_ADMIN_ACT = re.compile(r"(\d{4}/\d+)(?: (?:m\.)?(\S+))?")
_DECISION = re.compile(r"\S.* E\.\s?\d{4}/\d+ K\.\s?\d{4}/\d+")


class StatuteArticle(NamedTuple):
    number: str
    article: str


class AdminActSection(NamedTuple):
    act: str
    # None: the künye names the whole act ("2020/8"), which is read section by section.
    section: str | None


def statute_article(ref: str) -> StatuteArticle | None:
    found = _STATUTE.fullmatch(ref.strip())
    return StatuteArticle(*found.groups()) if found else None


def admin_act_section(ref: str) -> AdminActSection | None:
    found = _ADMIN_ACT.fullmatch(ref.strip())
    return AdminActSection(*found.groups()) if found else None


def mapped(ref: "SourceRef") -> bool:
    """The künye names a record of its category. Only statutes, administrative acts and
    decisions have a künye form; a source of another category cannot be required by künye."""
    if ref.category == "statute":
        return statute_article(ref.ref) is not None
    if ref.category == "admin_act":
        return admin_act_section(ref.ref) is not None
    if ref.category == "decision":
        return _DECISION.fullmatch(ref.ref.strip()) is not None
    return False


class DecisionKunye(NamedTuple):
    # The court as the künye writes it, without "Yargıtay" and without spaces, dots and commas:
    # "9hd", "hgk", "ibk", "istanbulbam3hd".
    court: str
    esas: str
    karar: str


# "9. HD E.2016/28920 K.2017/17860", "Yargıtay 9. HD, E. 2016/28920 K. 2017/17860, 12.03.2017",
# "HGK E. 2019/1 K. 2020/2": the court words, then the esas and karar numbers; what follows the
# karar number (the date) is not part of the künye.
_DECISION_NUMBERS = re.compile(
    r"(?P<court>\S.*?)[\s,]+E\.\s?(?P<esas>\d{4}/\d+)[\s,]+K\.\s?(?P<karar>\d{4}/\d+)(?![\d/])"
)


def _fold(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def decision_kunye(ref: str) -> DecisionKunye | None:
    """The court, esas and karar number of a decision's künye, in any of its writings; None for
    a text that is not one. Decisions are matched by these three, as the retrieval eval does."""
    found = _DECISION_NUMBERS.search(ref.strip())
    if found is None:
        return None
    spelled = _fold(found["court"]).replace("yargıtay", "")
    spelled = spelled.replace("hukuk genel kurulu", "hgk").replace("hukuk dairesi", "hd")
    court = re.sub(r"[\s.,]+", "", spelled)
    return DecisionKunye(court, found["esas"], found["karar"]) if court else None


# The statutes a question may name by their name alone: only names that mean one law.
_LAW_NAMES = {
    "iş kanunu": "4857",
    "sosyal sigortalar ve genel sağlık sigortası kanunu": "5510",
}
# A preceding word that makes "İş Kanunu" another law's name ("Basın İş Kanunu" is 5953).
_OTHER_LAW_PREFIX = {"basın", "deniz", "gemi"}
_ORDINAL = r"(?:nci|ncı|inci|ıncı|\.)?"


def _article(n: str) -> str:
    # An uppercase letter after the slash is part of the article ("18/A"); a Roman numeral or a
    # lowercase letter names a clause of it, and the article is read whole.
    return rf"(?P<article{n}>\d{{1,3}})(?:/(?P<suffix{n}>[A-Za-zÇĞİÖŞÜçğıöşü]{{1,4}}))?"


# "m.102", "md. 102", "madde 102", or "102. madde", "102 nci maddesi": the article and its mark.
_ARTICLE_MARKED = rf"(?:(?:m\.|md\.|madde)\s*{_article('1')}|{_article('2')}\s*{_ORDINAL}\s*madde)"
_NUMBERED_STATUTE = re.compile(
    r"(?<![\d/.\w])(?P<law>\d{4})(?!\d)"
    r"(?:\s+(?:sayılı|s\.)(?:\s+\S+){0,8}?\s+(?:Kanun\w*|K\.))?\s*,?\s*" + _ARTICLE_MARKED,
    re.IGNORECASE,
)
_NAMED_STATUTE = re.compile(
    r"(?<!\w)(?P<name>sosyal\s+sigortalar\s+ve\s+genel\s+sağlık\s+sigortası\s+kanunu|iş\s+kanunu)"
    r"(?:['’]\w+)?\s*,?\s*"
    rf"(?:{_ARTICLE_MARKED}|{_article('3')}(?=/))",
    re.IGNORECASE,
)
_ADMIN_NUMBER = r"(?<![\d/.])(?P<act>20\d{2}/\d{1,3})(?![\d/])"
# A section after the act number ("2020/8 m.2.5", "genelgenin 2.5 maddesi"): a numbered heading of
# at least two levels, marked by "m."/"md."/"madde" before it or "madde" after it.
_HEADING = r"\d+(?:\.\d+)+(?![\d/])"
_ACT_SECTION = (
    rf"(?:\s*,?\s*(?:(?:m\.|md\.|madde)\s*(?P<s1>{_HEADING})"
    rf"|(?P<s2>{_HEADING})\s*{_ORDINAL}\s*madde))?"
)
_ACT_BEFORE_WORD = re.compile(
    _ADMIN_NUMBER + r"\s*(?:sayılı\s+)?(?:\w+\s+){0,2}?genelge\w*" + _ACT_SECTION,
    re.IGNORECASE,
)
_ACT_AFTER_WORD = re.compile(
    r"genelge\w*\s*(?:no|sayı)?\.?:?\s*" + _ADMIN_NUMBER + _ACT_SECTION, re.IGNORECASE
)
_ACT_MARKED_SECTION = re.compile(
    _ADMIN_NUMBER + rf"\s*(?:m\.|md\.)\s*(?P<s1>{_HEADING})", re.IGNORECASE
)
_SECTION = re.compile(r"(?:(?P<prefix>\S+-)?)(?P<head>\d+\.\d+)(?:\.\d+)+")


def _statute_ref(law: str, match: re.Match[str]) -> str:
    article = next(
        match[g]
        for g in ("article1", "article2", "article3")
        if g in match.groupdict() and match[g]
    )
    suffix = next(
        (
            match[g]
            for g in ("suffix1", "suffix2", "suffix3")
            if g in match.groupdict() and match[g]
        ),
        None,
    )
    if suffix and len(suffix) == 1 and suffix.isupper() and suffix not in ("I", "V", "X"):
        article = f"{article}/{suffix}"
    return f"{law} m.{article}"


def named_in_question(question: str) -> list["SourceRef"]:
    """The statute articles and genelges the question names by künye ("5510 102. madde",
    "5510 sayılı Kanunun 102. maddesi", "4857 m.18", "İş Kanunu 25/II", "2020/8 sayılı
    genelge", "2020/8 m.2.5"), in the order they stand. Deterministic: a form not listed here is
    not read by künye and is left to the search. A genelge number needs the word "genelge" next to
    it, or a section mark ("m.") and a section of two levels or more after it."""
    from agent.topics import SourceRef

    found: list[tuple[int, str, str]] = []
    for match in _NUMBERED_STATUTE.finditer(question):
        if 1900 <= int(match["law"]) < 2100:  # a year, not a law number
            continue
        ref = _statute_ref(match["law"], match)
        found.append((match.start(), ref, "statute"))
    for match in _NAMED_STATUTE.finditer(question):
        before = question[: match.start()].split()
        if (
            _fold(match["name"]).startswith("iş")
            and before
            and _fold(before[-1]) in _OTHER_LAW_PREFIX
        ):
            continue
        law = _LAW_NAMES[" ".join(_fold(match["name"]).split())]
        found.append((match.start(), _statute_ref(law, match), "statute"))
    for pattern in (_ACT_BEFORE_WORD, _ACT_AFTER_WORD, _ACT_MARKED_SECTION):
        for match in pattern.finditer(question):
            section = match["s1"] or match.groupdict().get("s2")
            ref = f"{match['act']} m.{section}" if section else match["act"]
            found.append((match.start("act"), ref, "admin_act"))
    refs: list[SourceRef] = []
    for _, ref, category in sorted(found):
        if all(r.ref != ref for r in refs):
            refs.append(SourceRef(ref=ref, category=category))
    return refs


_SECTION_REF = re.compile(r"(?P<act>\d{4}/\d+)\b.*?\bm\.(?P<section>\S+)$")


def parent_section(ref: str) -> str | None:
    """The künye of the parent section of a genelge section: "2020/8 m.2.5.1.6" -> "2020/8 m.2.5"
    (the first two levels of a numbered heading, also after a prefix: "K2-B3-2.1.3" ->
    "K2-B3-2.1"). None for a section with no more than two levels, or not a section."""
    found = _SECTION_REF.search(ref.strip())
    if found is None:
        return None
    head = _SECTION.fullmatch(found["section"])
    if head is None:
        return None
    return f"{found['act']} m.{head['prefix'] or ''}{head['head']}"


# The künye of the knowledge base manifest (`eval/kb_manifest.json`), as the index writes it: an
# article "4857 m.17", a transitional or additional article "5510 Geçici 6", "4857 Ek 3", a
# genelge section "2018/38 m.K3-2", "2020/8 m.2.5".
_SPECIAL = re.compile(r"(?i:(?P<kind>geçici|ek))\s+(?P<number>\d+)")
# A clause after a slash: a Roman numeral or a lowercase letter ("25/II-g", "14/1-5"); a single
# uppercase letter other than a Roman numeral is part of the article ("18/A").
_ARTICLE_SUFFIX = re.compile(r"(?P<article>\d+)(?:/(?P<suffix>[^/\s]+))?")


def _article_key(number: str, article: str) -> str | None:
    special = _SPECIAL.fullmatch(article.strip())
    if special is not None:
        return f"{number} {special['kind'].capitalize()} {special['number']}"
    found = _ARTICLE_SUFFIX.fullmatch(article.strip())
    if found is None:
        return None
    suffix = found["suffix"]
    if suffix and len(suffix) == 1 and suffix.isupper() and suffix not in ("I", "V", "X"):
        return f"{number} m.{found['article']}/{suffix}"
    return f"{number} m.{found['article']}"


def manifest_key(ref: str) -> str | None:
    """The manifest künye of a template künye: the article without its paragraph ("4857 m.18/1"
    -> "4857 m.18"), "5510 m.Geçici 6" -> "5510 Geçici 6", a genelge section as written. None for
    what the manifest does not list by künye: a whole genelge ("2020/8"), a decision, free text."""
    if (article := statute_article(ref)) is not None:
        return _article_key(article.number, article.article)
    section = admin_act_section(ref)
    if section is None or section.section is None:
        return None
    if section.section[0].isdigit() or section.section[0] == "K":
        return f"{section.act} m.{section.section}"
    return f"{section.act} {section.section}"


_LAW_IN_TEXT = r"(?<![\d/.,])(?P<law>\d{3,4})(?![\d/.,])"
_STATUTE_IN_TEXT = re.compile(
    _LAW_IN_TEXT
    + r"\s+(?:(?P<k1>(?i:geçici|ek))\s+m\.\s?(?P<n1>\d+)"
    + r"|m\.\s?(?P<k2>(?i:geçici|ek))\s+(?P<n2>\d+)"
    + r"|m\.\s?(?P<article>\d+)(?:-(?P<to>\d+)(?![\d./-]))?(?:/(?P<suffix>[A-ZÇĞİÖŞÜ])(?!\w))?)"
)
_ADMIN_IN_TEXT = re.compile(
    r"(?<![\d/.])(?P<act>20\d{2}/\d{1,3})(?![\d/])\s+(?:m\.\s?)?"
    r"(?P<section>K\d[\w.-]*[^\W_]|\d+(?:\.\d+)+)"
)


# A bare article after a künye of the same sentence ("4857 m.46, m.47 ve m.48'in"): the article
# alone, with the same range and suffix forms. Not a genelge section ("m.2.5").
_BARE_ARTICLE = re.compile(
    r"(?<![\w.])m\.\s?(?P<article>\d+)(?![\d]|\.\d)(?:-(?P<to>\d+)(?![\d./-]))?"
    r"(?:/(?P<suffix>[A-ZÇĞİÖŞÜ])(?!\w))?"
)
# The end of a sentence: ".", "!" or "?" before a space and a capital letter, or at the end. The
# dot of an ordinal ("9. HD", "46. madde") is not one.
_SENTENCE_END = re.compile(r"(?<!\s\d)(?<!\s\d\d)(?<!\s\d\d\d)[.!?](?=\s+[A-ZÇĞİÖŞÜ\"'(]|\s*$)")


def _article_keys(law: str, m: re.Match[str]) -> list[str]:
    first = int(m["article"])
    last = int(m["to"]) if m["to"] and int(m["to"]) > first else first
    suffix = m["suffix"]
    if suffix and suffix not in ("I", "V", "X") and last == first:
        return [f"{law} m.{first}/{suffix}"]
    return [f"{law} m.{n}" for n in range(first, last + 1)]


def kunyes_in_text(text: str) -> list[str]:
    """The statute articles and genelge sections a template text names by künye, as manifest
    künye ("4857 m.17", "1475 m.14/1" -> "1475 m.14", "5510 Geçici m.6" -> "5510 Geçici 6",
    "2018/38 K2-B3-7" -> "2018/38 m.K2-B3-7"), in order, without repeats. An article range
    ("4857 m.18-21") names each article of it. A bare article in a list after a künye of the same
    sentence ("4857 m.46, m.47 ve m.48") takes that künye's law number; a künye of a genelge
    between them stops it. Deterministic and narrow: an article with no law number before it in
    its sentence ("m.50") or a whole act ("2018/38 sayılı genelge") is not a künye here."""
    found: list[tuple[int, str]] = []
    # The law number in force at each position: (start, end, law or None for a genelge).
    anchors: list[tuple[int, int, str | None]] = []
    for m in _STATUTE_IN_TEXT.finditer(text):
        law = m["law"]
        if 1900 <= int(law) < 2100:  # a year, not a law number
            continue
        anchors.append((m.start(), m.end(), law))
        if (kind := m["k1"] or m["k2"]) is not None:
            found.append((m.start(), f"{law} {kind.capitalize()} {m['n1'] or m['n2']}"))
            continue
        found.extend((m.start(), key) for key in _article_keys(law, m))
    for m in _ADMIN_IN_TEXT.finditer(text):
        anchors.append((m.start(), m.end(), None))
        found.append((m.start(), f"{m['act']} m.{m['section']}"))
    anchors.sort()
    ends = [e.end() for e in _SENTENCE_END.finditer(text)]
    for m in _BARE_ARTICLE.finditer(text):
        if any(start <= m.start() < end for start, end, _ in anchors):
            continue  # part of a künye with its law number
        sentence_start = max((e for e in ends if e <= m.start()), default=0)
        before = [a for a in anchors if sentence_start <= a[0] and a[1] <= m.start()]
        if before and (law := before[-1][2]) is not None:
            found.extend((m.start(), key) for key in _article_keys(law, m))
    keys: list[str] = []
    for _, key in sorted(found, key=lambda item: item[0]):
        if key not in keys:
            keys.append(key)
    return keys
