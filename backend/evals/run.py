"""Run the agent evals against real models and write a report.

    cd backend
    uv run python -m evals.run                                   # AGENT_MODEL from .env
    uv run python -m evals.run -m openai:gpt-6-luna -m anthropic:claude-sonnet-5-5
    uv run python -m evals.run -m openai:gpt-6-luna -k sweep     # only ids containing "sweep"

Needs the provider keys in backend/.env. Writes evals/results/<timestamp>.json (everything,
including the text of failed answers) and prints a comparison table. The 30 prompts cost
well under a cent on gpt-6-luna.
"""

import argparse
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from app.config import settings
from app.llm import get_model
from app.observability import setup_tracing
from evals.harness import load_cases, run_case, summarise

RESULTS_DIR = Path(__file__).parent / "results"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-m", "--model", action="append", help="<provider>:<model>, repeatable")
    parser.add_argument("-k", "--filter", default="", help="only case ids containing this")
    args = parser.parse_args()
    setup_tracing("aero-lab-evals")  # each prompt's agent run becomes a trace
    specs = args.model or [settings.AGENT_MODEL]
    cases = [c for c in load_cases() if args.filter in c["id"]]

    report = {"run_at": datetime.now(UTC).isoformat(), "n_cases": len(cases), "models": {}}
    for spec in specs:
        model = get_model(spec)
        results = []
        for case in cases:
            result = run_case(case, model)
            results.append(result)
            print(f"{spec:32} {case['id']:24} {'pass' if result.passed else 'FAIL'}")
        report["models"][spec] = summarise(results) | {"cases": [asdict(r) for r in results]}

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{datetime.now(UTC):%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(report, indent=2))
    print_table(report)
    print(f"\nFull results: {out}")


def print_table(report: dict) -> None:
    def cell(block):
        low, high = block["ci95"]
        return f"{block['passed']}/{block['n']} ({low:.0%}-{high:.0%})"

    models = report["models"]
    rows = [("overall", {m: s["overall"] for m, s in models.items()})]
    first = next(iter(models.values()))
    rows += [(c, {m: s["by_category"][c] for m, s in models.items()}) for c in first["by_category"]]
    rows += [
        (f"check: {c}", {m: s["by_check"][c] for m, s in models.items()})
        for c in first["by_check"]
        if first["by_check"][c]["n"]
    ]
    print("\n| | " + " | ".join(models) + " |")
    print("|---" * (len(models) + 1) + "|")
    for name, blocks in rows:
        print(f"| {name} | " + " | ".join(cell(blocks[m]) for m in models) + " |")
    print(
        "| median latency | "
        + " | ".join(f"{s['median_latency_s']:.1f} s" for s in models.values())
        + " |"
    )
    print(
        "| tokens in/out | "
        + " | ".join(f"{s['tokens']['input']}/{s['tokens']['output']}" for s in models.values())
        + " |"
    )


if __name__ == "__main__":
    main()
