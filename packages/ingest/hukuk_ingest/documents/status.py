"""Legal status of a whole document (task 27b): `yururlukte` | `mulga` | `bilinmiyor`.

Only an explicit statement about the document itself sets it, in the file name or in the head of
the document (the lines before its first unit):

- `mulga`: the word "MÜLGA" / "mülga" in the file name ("MÜLGA 506 Sayılı ... .doc"); a head
  line that is the word alone or "(MÜLGA)"; a head sentence "Bu Yönetmelik / Tebliğ / Genelge /
  Kanun ... yürürlükten kaldırılmıştır" whose subject is the document itself: not one where the
  document is the instrument ("Bu Genelge ile ... yürürlükten kaldırılmıştır") or where another
  document named by its number or date is repealed ("Bu Genelge yürürlüğe girdiğinde 2008/77
  sayılı Genelge yürürlükten kaldırılmıştır"); "Bu Yönetmelik, ... tarihli Karar ile yürürlükten
  kaldırılmıştır" still is (the named document is the agent);
- `yururlukte`: "(yürürlükte)" in the file name or a head line that is "YÜRÜRLÜKTE" or
  "(Yürürlükte)".

A provision that repeals another text ("... Yönetmeliği yürürlükten kaldırılmıştır." in its last
articles), an amendment note "(Mülga: RG-...)" on one provision, or a quotation never counts:
they are not in the head, or not about the document. Everything else is `bilinmiyor`; the status
is never inferred from dates or from other documents (md. 25).
"""

import re

YURURLUKTE, MULGA, BILINMIYOR = "yururlukte", "mulga", "bilinmiyor"
STATUSES = (YURURLUKTE, MULGA, BILINMIYOR)
HEAD_LINES = 15  # head lines read when the unit structure does not say where the head ends

_NAME_MULGA_RE = re.compile(r"(?<![^\W\d_])m[üu]lga(?![^\W\d_])", re.IGNORECASE)
_NAME_IN_FORCE_RE = re.compile(r"\(\s*y[üu]r[üu]rl[üu]kte\s*\)", re.IGNORECASE)
_LINE_MULGA_RE = re.compile(r"^\W*(?:\(\s*)?(?:MÜLGA|Mülga)(?:\s*\))?\W*$")
_LINE_IN_FORCE_RE = re.compile(r"^\W*(?:\(\s*)?(?:YÜRÜRLÜKTE|Yürürlükte)(?:\s*\))?\W*$")
_SELF_REPEAL_RE = re.compile(
    r"\bBu\s+(?:Yönetmelik|Tebliğ|Genelge|Genel\s+Yazı|yazı|Kanun|Talimat|İç\s+Emri)\b"
    r"[^.]{0,200}?\byürürlükten\s+kaldırıl(?:mıştır|dı)",
    re.IGNORECASE,
)
# "Bu Genelge ile ...": the document is the instrument of the repeal, not its object.
_INSTRUMENT_RE = re.compile(r"^Bu\s+\S+(?:\s+(?:Yazı|Emri))?\s*,?\s+ile\b", re.IGNORECASE)
_NAMED_DOCUMENT_RE = re.compile(r"\b(?:sayılı|tarihli)\b", re.IGNORECASE)
_AGENT_RE = re.compile(r"\bile\b", re.IGNORECASE)


def _repeals_itself(sentence: str) -> bool:
    """A "Bu <document> ... yürürlükten kaldırılmıştır" sentence whose object is the document."""
    if _INSTRUMENT_RE.match(sentence):
        return False
    named = list(_NAMED_DOCUMENT_RE.finditer(sentence))
    # a document named by number or date is the object unless "ile" makes it the agent
    return not named or bool(_AGENT_RE.search(sentence, named[-1].end()))


def legal_status(file_name: str, head: str) -> tuple[str, str | None]:
    """(status, evidence): the evidence quotes what was read ("file_name: MÜLGA", "head: ...")."""
    if m := _NAME_MULGA_RE.search(file_name):
        return MULGA, f"file_name: {m.group(0)}"
    if m := _NAME_IN_FORCE_RE.search(file_name):
        return YURURLUKTE, f"file_name: {m.group(0)}"
    lines = [ln.strip() for ln in head.splitlines() if ln.strip()]
    for line in lines:
        if _LINE_MULGA_RE.match(line):
            return MULGA, f"head: {line}"
        if _LINE_IN_FORCE_RE.match(line):
            return YURURLUKTE, f"head: {line}"
    for m in _SELF_REPEAL_RE.finditer(" ".join(lines)):
        if _repeals_itself(m.group(0)):
            return MULGA, f"head: {m.group(0)}"
    return BILINMIYOR, None
