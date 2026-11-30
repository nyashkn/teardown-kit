"""subject.yml -> Seed records (pure; the CLI writes the file)."""

from __future__ import annotations

import hashlib

import yaml

from teardown_kit.contracts import Seed


def seed_id(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest()[:12]


def seeds_from_subject(text: str) -> list[Seed]:
    s = yaml.safe_load(text) or {}
    out = [Seed(id=seed_id(u), url=u) for u in s.get("seeds") or []]
    out += [
        Seed(id=seed_id(u), url=u, origin="third_party")
        for u in s.get("third_party") or []
    ]
    return out
