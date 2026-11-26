"""Turn token usage into money, with peak and off-peak bands.

Rates live in a YAML file updated by hand (``rates.yaml`` next to this module by
default, or the path in ``AFTERMATH_RATES``). Costs are estimates: the account
balance, read before and after long operations, is the reference.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path

import yaml

DEFAULT_RATES = Path(__file__).with_name("rates.yaml")


@dataclass(frozen=True)
class Usage:
    cache_hit: int = 0
    cache_miss: int = 0
    output: int = 0

    @property
    def input(self) -> int:
        return self.cache_hit + self.cache_miss

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.cache_hit + other.cache_hit,
            self.cache_miss + other.cache_miss,
            self.output + other.output,
        )

    @classmethod
    def from_api(cls, usage: dict | None) -> Usage:
        """Read an OpenAI-compatible ``usage`` block.

        DeepSeek reports ``prompt_cache_hit_tokens`` and ``prompt_cache_miss_tokens``;
        other providers report ``prompt_tokens_details.cached_tokens``.
        """
        u = usage or {}
        output = int(u.get("completion_tokens") or 0)
        if "prompt_cache_hit_tokens" in u or "prompt_cache_miss_tokens" in u:
            return cls(
                int(u.get("prompt_cache_hit_tokens") or 0),
                int(u.get("prompt_cache_miss_tokens") or 0),
                output,
            )
        prompt = int(u.get("prompt_tokens") or 0)
        cached = int((u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
        return cls(cached, prompt - cached, output)


@dataclass(frozen=True)
class ModelRates:
    cache_hit: float
    cache_miss: float
    output: float


@dataclass(frozen=True)
class PeakWindow:
    days: frozenset[int]
    start: time
    end: time

    def contains(self, t: datetime) -> bool:
        return t.weekday() in self.days and self.start <= t.time() < self.end


class UnknownModel(KeyError):
    pass


@dataclass(frozen=True)
class Rates:
    models: dict[str, ModelRates]
    off_peak_factor: float
    peak_windows: tuple[PeakWindow, ...]
    off_peak_dates: frozenset[date] = frozenset()
    aliases: dict[str, str] | None = None

    def for_model(self, model: str) -> ModelRates:
        name = (self.aliases or {}).get(model, model)
        try:
            return self.models[name]
        except KeyError:
            raise UnknownModel(
                f"no rates for model {model!r}; add it to the rates file ({', '.join(self.models)} known)"
            ) from None

    def is_peak(self, at: datetime) -> bool:
        t = at.astimezone(UTC) if at.tzinfo else at.replace(tzinfo=UTC)
        if t.date() in self.off_peak_dates:
            return False
        return any(w.contains(t) for w in self.peak_windows)

    def cost(self, model: str, usage: Usage, at: datetime) -> float:
        r = self.for_model(model)
        factor = 1.0 if self.is_peak(at) else self.off_peak_factor
        per_million = (
            usage.cache_hit * r.cache_hit
            + usage.cache_miss * r.cache_miss
            + usage.output * r.output
        )
        return per_million / 1_000_000 * factor


def _hhmm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def load_rates(path: str | os.PathLike | None = None) -> Rates:
    path = Path(path or os.environ.get("AFTERMATH_RATES") or DEFAULT_RATES)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Rates(
        models={k: ModelRates(**v) for k, v in raw["models"].items()},
        off_peak_factor=float(raw.get("off_peak_factor", 1.0)),
        peak_windows=tuple(
            PeakWindow(frozenset(w["days"]), _hhmm(w["start"]), _hhmm(w["end"]))
            for w in raw.get("peak_windows") or []
        ),
        off_peak_dates=frozenset(
            date.fromisoformat(str(d)) for d in raw.get("off_peak_dates") or []
        ),
        aliases=raw.get("aliases") or {},
    )
