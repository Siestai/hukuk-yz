"""The waitlist of the closed beta (task 34): the public form and the admin list."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

Profession = Literal["mali_musavir", "ik_uzmani", "avukat", "diger"]
WaitlistStatus = Literal["new", "invited", "declined"]

PROFESSIONS: tuple[Profession, ...] = ("mali_musavir", "ik_uzmani", "avukat", "diger")
WAITLIST_STATUSES: tuple[WaitlistStatus, ...] = ("new", "invited", "declined")

# One "@", no spaces, a dot in the domain: a sanity check, not a deliverability check.
_EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _no_control_characters(value: str) -> str:
    if _CONTROL.search(value):
        raise ValueError("control characters are not allowed")
    return value


def _email(value: str) -> str:
    if not _EMAIL.match(value):
        raise ValueError("not an e-mail address")
    # The database has no `lower(email)` constraint: the API is the only way in, so this is the one
    # place that makes the unique index case-insensitive.
    return value.lower()


# Trimmed before the length is checked, so a name of spaces is too short.
Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=120),
    AfterValidator(_no_control_characters),
]
City = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=2, max_length=80),
    AfterValidator(_no_control_characters),
]
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=3, max_length=254),
    AfterValidator(_email),
]


class WaitlistStatusResponse(BaseModel):
    open: bool
    # The privacy-notice version the form must send back as `consent_version`.
    consent_version: str


class WaitlistRequest(BaseModel):
    full_name: Name
    email: Email
    profession: Profession
    city: City
    consent: Literal[True]
    consent_version: str = Field(max_length=100)
    # A hidden field a person never fills; a bot that does gets the same 202 and no record.
    website: str = Field(default="", max_length=500)


class WaitlistAccepted(BaseModel):
    status: Literal["received"] = "received"


class WaitlistEntryOut(BaseModel):
    """An entry as the admin list shows it; the IP hash never leaves the API."""

    id: uuid.UUID
    full_name: str
    email: str
    profession: Profession
    city: str
    consent_version: str
    consented_at: datetime
    created_at: datetime
    status: WaitlistStatus


class WaitlistListResponse(BaseModel):
    total: int
    items: list[WaitlistEntryOut]


class WaitlistStatusUpdate(BaseModel):
    status: WaitlistStatus
