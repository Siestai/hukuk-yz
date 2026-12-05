"""The künye strings of the topic templates ("4857 m.18", "2020/8 m.2.6.2.5",
"9. HD E.2016/28920 K.2017/17860", "yonetmelik-yillik-ucretli-izin-yonetmeligi m.4"): which
knowledge base record each one names.

A unit of a yönetmelik, tebliğ or genel yazı is named by the künye the loader writes
(`hukuk_models.document_kunye`, task 27b), or a yönetmelik or tebliğ by its name and article as a
person writes it ("Yıllık Ücretli İzin Yönetmeliği m.4", `named_document`); the reader resolves a
name to the künye of the knowledge base (task 27c).

A künye that is not in the form of its category names no record. It is never searched as free
text: the reader reports it as a missing source instead (md. 25).
"""

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, NamedTuple

from hukuk_models.document_kunye import KEY_PREFIX, document_kunye, slug, whole_unit

if TYPE_CHECKING:
    from agent.topics import SourceRef

_STATUTE = re.compile(r"(\d+) m\.(\S.*)")
# The section is a numbered heading ("m.2.6.2.5", "m.K2-B3-2.1.1"), the opening ("Giriş") or a
# window ("b.4"). The act is its number, or the key of one without a number (task 27b:
# "talimat-calisma-talimati").
_ADMIN_ACT = re.compile(
    r"(\d{4}/\d+|(?:genelge|ic-emri|talimat)-[a-z0-9]+(?:-[a-z0-9]+)*)(?: (?:m\.)?(\S+))?"
)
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


# The words before a regulation's name that `document_keys` drops (a capitalised first word of the
# sentence: "Peki", "Sayın"); the name may also start after a conjunction ("İş Kanunu ve Yıllık
# Ücretli İzin Yönetmeliği"). A name the keys do not find is looked up by the search
# (`document_match`). At most `MAX_DOCUMENT_KEYS` keys are tried, each one a read.
LEADING_WORDS = 2
MAX_DOCUMENT_KEYS = 8
_CONJUNCTIONS = {"ve", "ile", "veya"}
# Words that point back to a regulation named before ("Bu Yönetmelik", "Söz konusu Yönetmelik",
# "Anılan Yönetmeliğin"): they name no document, and the words before them are not its name.
_DEMONSTRATIVES = (
    ("bu",),
    ("şu",),
    ("işbu",),
    ("söz", "konusu"),
    ("ilgili",),
    ("anılan",),
    ("aynı",),
)
# A word suffix of the name that is only the end of a longer document name ("İzin" of "Yıllık
# Ücretli İzin") is too weak to resolve by: at least this many words.
MIN_SUFFIX_WORDS = 2


def after_demonstrative(words: Sequence[str]) -> tuple[str, ...]:
    """The words of a name after its last demonstrative ("Bu", "Söz konusu", "İlgili", "Anılan",
    "Aynı"): `("Peki", "Bu")` -> `()`, a name with none as it is."""
    folded = [_fold(w) for w in words]
    cut = 0
    for i in range(len(folded)):
        for phrase in _DEMONSTRATIVES:
            if tuple(folded[i : i + len(phrase)]) == phrase:
                cut = max(cut, i + len(phrase))
    return tuple(words[cut:])


class NamedDocument(NamedTuple):
    """A yönetmelik or tebliğ named as a person writes it: "Yıllık Ücretli İzin Yönetmeliği m.4"."""

    # The words of the name before the head word, and the head ("Yönetmeliği", "Tebliğ").
    words: tuple[str, ...]
    head: str
    unit: str


# The head word of a regulation's name, in any case ending ("Yönetmeliğinin", "Tebliğe").
_REGULATION_HEAD = r"(?:Yönetmeli(?:ğ|k)|YÖNETMELİ(?:Ğ|K)|Tebli(?:ğ|g)|TEBLİ(?:Ğ|G))\w*"
# An article of a regulation as the künye writes it: "m.4", "Geçici 1", "Ek 2".
_DOCUMENT_UNIT = r"(?:m\.\d+[A-Za-z]?|Geçici \d+|Ek \d+)"
_NAMED_DOCUMENT = re.compile(
    rf"(?P<name>.*?\S)\s+(?P<head>{_REGULATION_HEAD})\s+(?P<unit>{_DOCUMENT_UNIT})"
)


def named_document(ref: str) -> NamedDocument | None:
    """The name and unit of a regulation künye written by its name; None for any other text, and
    for a name that is only a demonstrative ("Bu Yönetmelik m.4": it names the context, not a
    document)."""
    found = _NAMED_DOCUMENT.fullmatch(" ".join(ref.split()))
    if found is None:
        return None
    words = after_demonstrative(found["name"].split())
    return NamedDocument(words, found["head"], found["unit"]) if words else None


def _teblig(head: str) -> bool:
    return _fold(head).startswith("tebli")


def _heads(named: NamedDocument) -> tuple[str, tuple[str, str]]:
    """The kind of the document and the two slugs its head word may have in a key."""
    if _teblig(named.head):
        return "teblig", ("tebligi", "teblig")
    return "yonetmelik", ("yonetmeligi", "yonetmelik")


def document_keys(named: NamedDocument) -> list[str]:
    """The keys of the knowledge base that the name may be (`hukuk_models.document_kunye`: kind
    and file name), most words first, at most `MAX_DOCUMENT_KEYS`: the name may stand after
    other words of the sentence ("Peki Yıllık Ücretli İzin Yönetmeliği": up to `LEADING_WORDS`
    dropped) or after a conjunction ("İş Kanunu ve Yıllık Ücretli İzin Yönetmeliği", two words or
    more after it), and its head word in any case ending may come from "Yönetmelik" or
    "Yönetmeliği" ("Yönetmeliğin")."""
    kind, pair = _heads(named)
    written = slug(named.head)
    heads = sorted(pair, key=lambda h: h != written)  # the head as written first
    words = named.words
    starts = set(range(min(len(words), LEADING_WORDS + 1)))
    starts |= {
        i + 1
        for i, w in enumerate(words)
        if _fold(w) in _CONJUNCTIONS and len(words) - i - 1 >= MIN_SUFFIX_WORDS
    }
    keys: list[str] = []
    for start in sorted(starts):
        name = slug(" ".join(words[start:]))
        for head in heads:
            if name and (key := f"{KEY_PREFIX[kind]}-{name}-{head}") not in keys:
                keys.append(key)
    return keys[:MAX_DOCUMENT_KEYS]


def document_match(named: NamedDocument, keys: Sequence[str]) -> str | None:
    """Of the document `keys` (a search's hits, in its order), the one the name means: the longest
    word suffix of the name that is the key's name (the key without its prefix, up to its head
    word: "yonetmelik-yillik-ucretli-izin-yonetmeligi-18-08-2021" has "yillik ucretli izin"), or,
    of `MIN_SUFFIX_WORDS` or more, the end of it. "İş Kanunu ve Yıllık Ücretli İzin" finds
    "yonetmelik-yillik-ucretli-izin-yonetmeligi". None when no key is of the name's kind or none
    matches."""
    kind, heads = _heads(named)
    prefix = f"{KEY_PREFIX[kind]}-"
    bodies: list[tuple[str, list[str]]] = []
    for key in keys:
        if not key.startswith(prefix):
            continue
        words = key.removeprefix(prefix).split("-")
        at = next((i for i, w in enumerate(words) if w in heads), None)
        if at:
            bodies.append((key, words[:at]))
    name = slug(" ".join(named.words)).split("-")
    for size in range(len(name), 0, -1):
        suffix = name[-size:]
        if exact := next((k for k, body in bodies if body == suffix), None):
            return exact
        if size >= MIN_SUFFIX_WORDS and (
            longer := next((k for k, body in bodies if body[-size:] == suffix), None)
        ):
            return longer
    return None


def mapped(ref: "SourceRef") -> bool:
    """The künye names a record of its category. Only statutes, administrative acts, decisions
    and the units of a yönetmelik, tebliğ or genel yazı have a künye form (a regulation also its
    name and article); a source of another category cannot be required by künye."""
    if ref.category == "statute":
        return statute_article(ref.ref) is not None
    if ref.category == "admin_act":
        return admin_act_section(ref.ref) is not None
    if ref.category == "decision":
        return _DECISION.fullmatch(ref.ref.strip()) is not None
    if ref.category in ("regulation", "general_letter"):
        found = document_kunye(ref.ref)
        if found is not None:
            return found.category == ref.category
        return ref.category == "regulation" and named_document(ref.ref) is not None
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
# A regulation named in a question with its article: "Yıllık Ücretli İzin Yönetmeliği 4. madde",
# "... Yönetmeliğinin 4 üncü maddesi", "... Tebliği m.5", "... Yönetmeliği madde 6". The name is
# the capitalised words before the head word (with the small words of a title between them).
_TITLE_WORD = r"[A-ZÇĞİÖŞÜ][\wçğıöşüÇĞİÖŞÜâîû,'’-]*"
_SMALL = r"(?:ve|ile|veya|ya|da|de|ilişkin|dair|hakkında|için|bu)"
_REGULATION_IN_QUESTION = re.compile(
    # The name starts a word: not a clause of a statute article before it ("25/II ve Yıllık ...").
    rf"(?<![\w/])(?P<name>{_TITLE_WORD}(?:\s+(?:{_SMALL}\s+)*{_TITLE_WORD})*)\s+(?P<head>{_REGULATION_HEAD})"
    rf"(?:['’]\w+)?\s*,?\s*(?:(?:m\.|md\.|madde)\s*(?P<a1>\d{{1,3}})(?!\d)"
    rf"|(?P<a2>\d{{1,3}})\s*(?:['’]?(?:[ıiuü]?nc[ıiuü])|\.)?\s*madde)"
)


def _regulation_ref(match: re.Match[str]) -> str:
    """ "Yıllık Ücretli İzin Yönetmeliği m.4": the name as written, the head word without its
    case ending ("Yönetmeliğinin" -> "Yönetmeliği"), the article as "m.N"."""
    head = match["head"]
    if _teblig(head):
        written = "Tebliği" if _fold(head).startswith(("tebliği", "tebligi")) else "Tebliğ"
    else:
        written = "Yönetmeliği" if _fold(head).startswith("yönetmeliği") else "Yönetmelik"
    name = " ".join(after_demonstrative(match["name"].split()))
    return f"{name} {written} m.{match['a1'] or match['a2']}"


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
    """The statute articles, genelges and regulation articles the question names by künye ("5510
    102. madde", "5510 sayılı Kanunun 102. maddesi", "4857 m.18", "İş Kanunu 25/II", "2020/8
    sayılı genelge", "2020/8 m.2.5", "Yıllık Ücretli İzin Yönetmeliği 4. madde"), in the order
    they stand. Deterministic: a form not listed here is not read by künye and is left to the
    search. A genelge number needs the word "genelge" next to it, or a section mark ("m.") and a
    section of two levels or more after it. A regulation is named by its name (`named_document`),
    which the reader resolves to its künye."""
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
    for match in _REGULATION_IN_QUESTION.finditer(question):
        # "Bu Yönetmelik 4. madde" points back to the context: no document künye.
        if after_demonstrative(match["name"].split()):
            found.append((match.start(), _regulation_ref(match), "regulation"))
    refs: list[SourceRef] = []
    for _, ref, category in sorted(found):
        if all(r.ref != ref for r in refs):
            refs.append(SourceRef(ref=ref, category=category))
    return refs


# A transitional or additional article written without the article mark ("5510 Geçici 9"), as
# the manifest writes it: the reader's künye has the mark ("5510 m.Geçici 9").
_SPECIAL_ARTICLE = re.compile(
    r"(?P<law>\d{3,4})\s+(?:m\.\s*)?(?P<kind>(?i:geçici|ek))\s+(?P<n>\d+)"
)


def provision_ref(text: str) -> "SourceRef | None":
    """The one article, genelge section or document unit a künye names (task 154b: the
    determining provisions the intake model names): "5510 m.102/2", "5510 m.Geçici 9" (also
    "5510 Geçici 9"), "2020/8 m.8.2.1", a yönetmelik unit by key or by name, or a form the
    question parser reads ("5510 sayılı Kanunun 102. maddesi"). None for anything else: a whole
    law or genelge, a decision, two provisions, free text. Deterministic; nothing is guessed."""
    from agent.topics import SourceRef

    written = " ".join(text.split())
    if (special := _SPECIAL_ARTICLE.fullmatch(written)) is not None:
        kind = special["kind"].replace("İ", "i").lower().capitalize()
        return SourceRef(ref=f"{special['law']} m.{kind} {special['n']}", category="statute")
    if (article := statute_article(written)) is not None:
        # One article ("102/2", "18/A", "Geçici 6"), not a list or prose after the mark.
        one = _article_key(article.number, article.article) is not None
        return SourceRef(ref=written, category="statute") if one else None
    if (act := admin_act_section(written)) is not None:
        return SourceRef(ref=written, category="admin_act") if act.section is not None else None
    if (doc := document_kunye(written)) is not None:
        found = SourceRef(ref=written, category=doc.category)
        return found if doc.unit is not None and mapped(found) else None
    named = named_in_question(written)
    if len(named) != 1:
        return None
    ref = named[0]
    if ref.category == "admin_act":
        act = admin_act_section(ref.ref)
        return ref if act is not None and act.section is not None else None
    return ref


_SECTION_REF = re.compile(r"(?P<act>\d{4}/\d+)\b.*?\bm\.(?P<section>\S+)$")


def parent_section(ref: str) -> str | None:
    """The künye of the parent section of a genelge section: "2020/8 m.2.5.1.6" -> "2020/8 m.2.5"
    (the first two levels of a numbered heading, also after a prefix: "K2-B3-2.1.3" ->
    "K2-B3-2.1"); a part of a long section ("2.5.1.6/2") has the parent of the section. None for
    a section with no more than two levels, a window ("b.4", "b.4/2": a window has none), or not
    a section."""
    found = _SECTION_REF.search(ref.strip())
    if found is None:
        return None
    head = _SECTION.fullmatch(whole_unit(found["section"]))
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
