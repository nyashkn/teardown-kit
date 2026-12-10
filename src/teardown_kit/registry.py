"""Provider registry. Providers register themselves; core never imports them (ADR 0003)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from importlib.metadata import entry_points

from pydantic import BaseModel

ProviderFn = Callable[[list[BaseModel], dict], list[BaseModel]]


class DryRun(Exception):
    """Raised by a provider that only printed its plan. The runner then writes no data and no manifest."""


@dataclass(frozen=True)
class Provider:
    stage: str
    name: str
    fn: ProviderFn
    inp: type[BaseModel]
    out: type[BaseModel]
    version: str = "0"


_REG: dict[tuple[str, str], Provider] = {}


def register(
    stage: str,
    name: str,
    *,
    inp: type[BaseModel],
    out: type[BaseModel],
    version: str = "0",
):
    def deco(fn: ProviderFn) -> ProviderFn:
        _REG[(stage, name)] = Provider(stage, name, fn, inp, out, version)
        return fn

    return deco


def get(stage: str, name: str) -> Provider:
    try:
        return _REG[(stage, name)]
    except KeyError:
        known = sorted(n for s, n in _REG if s == stage)
        raise KeyError(
            f"no provider {name!r} for stage {stage!r}; registered: {known}"
        ) from None


def all_providers() -> list[Provider]:
    return sorted(_REG.values(), key=lambda p: (p.stage, p.name))


def load_plugins(modules: list[str] | None = None) -> None:
    """Import entry-point group 'teardown_kit.providers' plus any --plugin modules."""
    for ep in entry_points(group="teardown_kit.providers"):
        ep.load()
    for m in modules or []:
        import_module(m)
