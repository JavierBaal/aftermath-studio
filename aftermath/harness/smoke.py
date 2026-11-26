"""First real call to the agents' provider.

    python -m aftermath.harness.smoke [--model deepseek-flash] [--max-cost 0.05] [--keep]

Builds the Salt Harbour example universe in a temporary folder (or in your universes
folder with --keep) and runs three character turns one after another:

1. Marta, day 3: nothing is cached yet.
2. Ion, day 3: shares the role instructions and the bible core with Marta, so that
   part of the prompt should come from the cache.
3. Marta again, day 4: same prefix as call 1, so almost all of it should be cached.

It prints what each character does, the tokens that hit and missed the cache, the
estimated cost, and the account balance before and after. Needs AGENTS_API_KEY in the
environment or in .env.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from aftermath.canon.seed import seed_universe

from .client import ChatClient, ProviderError
from .config import load_settings
from .loop import AgentFailed, CapReached, CostMeter, run_agent, summarize
from .pricing import load_rates
from .prompt import Prefix, output_instructions
from .tools import agent_tools

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "salt-harbour"


class CharacterBeat(BaseModel):
    action: str = Field(description="What you do today, concretely, in one or two sentences.")
    reason: str = Field(description="Why, from your desires, fears and what you know.")
    said_aloud: str | None = Field(
        default=None, description="Anything you say aloud today that matters, verbatim, or null."
    )
    near_the_water_at_317: bool = Field(
        description="Whether you are near the water when the lighthouse goes dark."
    )


ROLE = (
    "You play one character in a simulated town. You are that person and nobody else.\n\n"
    "# How to play\n\n"
    "- Act from your desires, fears and secret. Do not explain the world; live in it.\n"
    "- You only know what your profile and your tools tell you. Use what_i_know and "
    "relationships before deciding; do not invent facts you have not learnt.\n"
    "- People here are not always sensible: they get things wrong, exaggerate, avoid, "
    "take advantage. Be specific and small rather than dramatic.\n"
    "- Never contradict the bible's locked rules.\n\n" + output_instructions(CharacterBeat)
)


def task(day: int) -> str:
    return (
        f"Today is day {day} of the story. Decide what you do today and whether you go "
        "near the water tonight at 3:17."
    )


async def main(
    argv: list[str] | None = None, transport: httpx.AsyncBaseTransport | None = None
) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m aftermath.harness.smoke", description=__doc__.split("\n\n")[0]
    )
    ap.add_argument("--model", help="model id (default: AGENTS_MODEL)")
    ap.add_argument(
        "--max-cost", type=float, default=0.05, help="stop if the estimate passes this, in USD"
    )
    ap.add_argument(
        "--keep", action="store_true", help="create the universe in your universes folder"
    )
    args = ap.parse_args(argv)

    settings = load_settings()
    model = args.model or settings.agents_model
    rates = load_rates()
    try:
        rates.for_model(model)
    except KeyError as ex:
        print(ex, file=sys.stderr)
        return 2

    if args.keep:
        settings.universes_dir.mkdir(parents=True, exist_ok=True)
        parent, tmp = settings.universes_dir, None
    else:
        tmp = tempfile.TemporaryDirectory(prefix="aftermath-smoke-")
        parent = Path(tmp.name)

    universe = seed_universe(EXAMPLE, parent, git=args.keep)
    core = universe.read_document("bible/core.md").body
    print(f"Universe: {universe.root}  ·  model: {model}  ·  core: {universe.core_words()} words")

    meter = CostMeter(args.max_cost)
    plan = [("marta", 3), ("ion", 3), ("marta", 4)]
    try:
        async with ChatClient(
            settings.agents_base_url, settings.agents_api_key, transport=transport
        ) as client:
            before = await _balance(client)
            for n, (who, day) in enumerate(plan, 1):
                profile = universe.read_document(f"characters/{who}.md").body
                result = await run_agent(
                    client=client,
                    rates=rates,
                    model=model,
                    prefix=Prefix(ROLE, core, profile),
                    task=task(day),
                    output_model=CharacterBeat,
                    tools=agent_tools(universe, who, day),
                    meter=meter,
                    canon=universe.canon,
                    actor=who,
                    operation="smoke",
                )
                s = summarize(result)
                beat = result.output
                print(f"\n[{n}] {who}, day {day}")
                print(f"    does:  {beat.action}")
                print(f"    why:   {beat.reason}")
                if beat.said_aloud:
                    print(f"    says:  {beat.said_aloud!r}")
                print(f"    3:17 near the water: {'yes' if beat.near_the_water_at_317 else 'no'}")
                print(
                    f"    turns {s['turns']} · tools {', '.join(s['tools']) or '-'} · "
                    f"cache hit {s['cache_hit_tokens']} / miss {s['cache_miss_tokens']} "
                    f"({s['cache_hit_rate']:.0%}) · output {s['output_tokens']} · ${s['cost_usd']:.6f}"
                )
            after = await _balance(client)
    except (ProviderError, AgentFailed, CapReached) as ex:
        print(f"\nStopped: {type(ex).__name__}: {ex}", file=sys.stderr)
        return 1
    finally:
        universe.close()
        if tmp:
            tmp.cleanup()

    u = meter.usage
    print(
        f"\nTotal estimate: ${meter.spent:.6f}  ·  cache hit {u.cache_hit}, miss {u.cache_miss}, output {u.output}"
    )
    peak = "peak" if rates.is_peak(datetime.now(UTC)) else "off-peak"
    print(f"Rates applied: {peak}")
    for cur in sorted(set(before) | set(after)):
        b, a = before.get(cur), after.get(cur)
        if b is not None and a is not None:
            print(
                f"Balance {cur}: {b:.4f} → {a:.4f} (charged {b - a:.6f}; it can take a minute to update)"
            )
    if args.keep:
        print(f"Kept in {universe.root}")
    return 0


async def _balance(client: ChatClient) -> dict[str, float]:
    try:
        return await client.balance()
    except ProviderError:
        return {}


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
