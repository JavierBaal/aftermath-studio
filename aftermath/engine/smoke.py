"""Run a real arc on the Salt Harbour example.

    python -m aftermath.engine.smoke [--rounds 1] [--days 7] [--language es] [--trial] [--keep]

Builds the example universe (in a temporary folder, or in your universes folder with
--keep), runs one or more rounds from day 3 with every active character and the
referee, and prints what entered the canon, what was discarded and why, and the cost.
With --keep you can open the round reports afterwards in arcs/<arc>/.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import tempfile
from pathlib import Path

import httpx

from aftermath.canon.seed import seed_universe
from aftermath.harness import ChatClient, load_rates, load_settings
from aftermath.harness.smoke import EXAMPLE

from .rounds import Engine, run_arc


async def main(
    argv: list[str] | None = None, transport: httpx.AsyncBaseTransport | None = None
) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m aftermath.engine.smoke", description=__doc__.split("\n\n")[0]
    )
    ap.add_argument("--rounds", type=int, default=1)
    ap.add_argument("--days", type=int, default=7, help="in-world days per round")
    ap.add_argument(
        "--language", help="story language for this run, e.g. es (default: the example's)"
    )
    ap.add_argument("--trial", action="store_true", help="run as a trial: nothing enters the canon")
    ap.add_argument(
        "--keep", action="store_true", help="create the universe in your universes folder"
    )
    ap.add_argument(
        "--max-cost", type=float, default=0.20, help="stop if the estimate passes this, in USD"
    )
    args = ap.parse_args(argv)

    settings = load_settings()
    if args.keep:
        settings.universes_dir.mkdir(parents=True, exist_ok=True)
        parent, tmp = settings.universes_dir, None
    else:
        tmp = tempfile.TemporaryDirectory(prefix="aftermath-engine-")
        parent = Path(tmp.name)

    slug = "salt-harbour" if not args.keep else _free_slug(parent, "salt-harbour")
    universe = seed_universe(EXAMPLE, parent, slug, git=args.keep)
    if args.language:
        universe.config["story_language"] = args.language
        universe.save_config()
    print(f"Universe: {universe.root}  ·  language: {universe.config['story_language']}")
    print(f"Characters: {settings.agents_model}  ·  referee: {settings.referee_model}")

    try:
        async with ChatClient(
            settings.agents_base_url, settings.agents_api_key, transport=transport
        ) as client:
            engine = Engine(
                universe,
                client,
                load_rates(),
                settings.agents_model,
                settings.referee_model,
                max_concurrency=settings.max_concurrency,
            )
            out = await run_arc(
                engine,
                "a1",
                3,
                rounds=args.rounds,
                days_per_round=args.days,
                max_cost_usd=args.max_cost,
                trial=args.trial,
            )
        canon = universe.canon
        for r in out.rounds:
            res = r.resolution
            print(
                f"\n=== {r.spec.id} · days {r.spec.start_day}-{r.spec.end_day} · ${r.cost_usd:.4f}"
            )
            print(res.summary)
            print("\nCanon:")
            for f in res.facts:
                who = ", ".join(w.character for w in f.known_by)
                print(f"  {r.fact_ids.get(f.key, f.key)} day {f.day}: {f.text}  [known by {who}]")
            for le in res.learned:
                print(f"  {le.character} learns {le.fact_id} on day {le.since_day} ({le.how})")
            if res.conflicts:
                print("Conflicts:")
                for c in res.conflicts:
                    print(f"  {', '.join(c.between)}: {c.decision} ({c.reason})")
            if res.discarded:
                print("Discarded:")
                for d in res.discarded:
                    print(f"  {d.action_id}: {d.reason}")
            if res.closed_threads:
                print("Closed threads:")
                for c in res.closed_threads:
                    print(f"  {c.thread_id}: {c.how}")
            if res.open_threads:
                print("Open threads:")
                for t in res.open_threads:
                    print(f"  - {t}")
            if r.failed:
                print("No answer from: " + ", ".join(r.failed))
            print(f"Report: {r.report}")
        calls = canon.events("agent_call")
        hit = sum(e["cache_hit_tokens"] for e in calls)
        miss = sum(e["cache_miss_tokens"] for e in calls)
        print(
            f"\nTotal: ${out.cost_usd:.4f} in {len(calls)} calls · cache {hit / max(hit + miss, 1):.0%} "
            f"of {hit + miss} input tokens"
        )
        if out.stopped:
            print(f"Stopped: {out.stopped}", file=sys.stderr)
            return 1
    finally:
        universe.close()
        if tmp:
            tmp.cleanup()
    if args.keep:
        print(f"Kept in {universe.root}")
    return 0


def _free_slug(parent: Path, base: str) -> str:
    n, slug = 1, base
    while (parent / slug).exists():
        n += 1
        slug = f"{base}-{n}"
    return slug


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
