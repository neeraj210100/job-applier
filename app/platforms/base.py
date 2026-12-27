"""Platform adapter contracts and shared helpers."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx

from ..config import DEFAULT_USER_AGENT


class AdapterError(Exception):
    """Raised for invalid configuration or unrecoverable fetch failures."""


@dataclass
class JobListing:
    platform: str
    external_id: str
    title: str
    company: str
    location: str = ""
    remote: bool = False
    employment_type: str = ""
    salary: str = ""
    url: str = ""
    apply_url: str = ""
    description: str = ""
    tags: list[str] = field(default_factory=list)
    posted_at: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class FetchResult:
    listings: list[JobListing]
    warnings: list[str] = field(default_factory=list)


def config_field(
    name: str,
    label: str,
    *,
    type: str = "text",
    required: bool = False,
    help: str = "",
    default: Any = None,
    options: list[dict] | None = None,
    placeholder: str = "",
) -> dict:
    return {
        "name": name,
        "label": label,
        "type": type,
        "required": required,
        "help": help,
        "default": default,
        "options": options or [],
        "placeholder": placeholder,
    }


def credential_field(
    name: str,
    label: str,
    *,
    required: bool = True,
    help: str = "",
    placeholder: str = "",
) -> dict:
    return {
        "name": name,
        "label": label,
        "type": "password",
        "required": required,
        "help": help,
        "placeholder": placeholder,
    }


def make_http_client(timeout: float = 25.0) -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(timeout, connect=10.0),
        follow_redirects=True,
        headers={
            "User-Agent": DEFAULT_USER_AGENT + " ApplyPilot/1.0",
            "Accept": "application/json, text/plain, */*",
        },
    )


TOKEN_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")


def clean_tokens(raw: Any) -> list[str]:
    """Turn 'gitlab, https://boards.greenhouse.io/figma\\nstripe' into unique tokens."""
    if raw is None:
        return []
    if isinstance(raw, list):
        pieces = [str(x) for x in raw]
    else:
        pieces = re.split(r"[\s,;]+", str(raw))
    tokens: list[str] = []
    for piece in pieces:
        p = piece.strip().strip("/")
        if not p:
            continue
        m = re.search(r"(?:boards\.greenhouse\.io|job-boards\.greenhouse\.io|jobs\.lever\.co|jobs\.ashbyhq\.com)/([A-Za-z0-9_-]+)", p)
        if m:
            p = m.group(1)
        p = p.split("?")[0].split("#")[0].strip("/").lower()
        if p.startswith("www."):
            p = p[4:]
        if "/" in p:
            p = p.split("/")[0]
        if p and TOKEN_RE.match(p) and p not in tokens:
            tokens.append(p)
    return tokens[:30]


def looks_remote(location: str | None, title: str | None = "", extra: str | None = "") -> bool:
    blob = f"{location or ''} {title or ''} {extra or ''}".lower()
    return bool(re.search(r"\b(remote|work from home|wfh|anywhere|distributed)\b", blob))


class PlatformAdapter:
    key: str = ""
    name: str = ""
    tagline: str = ""
    description: str = ""
    auto_apply: bool = False
    docs_url: str = ""
    config_fields: list[dict] = []
    credential_fields: list[dict] = []
    examples: list[str] = []

    def catalog_entry(self) -> dict:
        return {
            "key": self.key,
            "name": self.name,
            "tagline": self.tagline,
            "description": self.description,
            "auto_apply": self.auto_apply,
            "docs_url": self.docs_url,
            "config_fields": self.config_fields,
            "credential_fields": self.credential_fields,
            "examples": self.examples,
        }

    def validate(self, config: dict | None, secrets: dict | None) -> tuple[dict, dict]:
        """Return normalised ``(config, secrets)`` or raise :class:`AdapterError`."""
        return dict(config or {}), dict(secrets or {})

    def fetch(self, *, config: dict, secrets: dict, profile: dict, http: httpx.Client, base_url: str) -> FetchResult:
        raise NotImplementedError

    def apply_mode(self, job: dict) -> str:
        """Return ``"auto"`` when this adapter can fill + submit the form, else ``"manual"``."""
        return "auto" if self.auto_apply else "manual"
