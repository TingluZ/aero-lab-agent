"""Gate curve: how many bad surrogate answers each trust signal catches for how many cases it
sends to the solver.

    cd backend
    uv run --with matplotlib python scripts/gate_curve.py \
        ../docs/validation/2026-12-23-openfoam-vs-airfrans.json \
        --plot ../docs/validation/2026-12-23-gate-curve.png

Reads the rows written by validate_openfoam.py (GNN answer, gate checks and a CFD reference per
case). A GNN answer is "bad" when its Cl is off the reference by more than the worker's
BAD_CL_ERROR. For each soft check, lowering its threshold escalates more cases: the curve plots
the share of bad cases caught against the share of all cases escalated, one point per possible
threshold. "gate" is the combined score the verdict uses (worst value / threshold over the soft
checks), so its point at 1.0 is today's verdict. A perfect signal rises to 100% caught at the
share of cases that are bad; a useless one follows the diagonal.

The reference is AirfRANS CFD (`--reference cfd`, finer mesh, the dataset's own truth) or this
app's OpenFOAM check (`--reference openfoam`), which is what the worker will score against.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run from backend/ without -m

from app.worker import BAD_CL_ERROR

SIGNALS = ["gate", "ensemble", "physics", "baseline", "novelty", "mesh"]


def scores(row: dict) -> dict[str, float]:
    """Each soft check's value / threshold (1.0 = at its threshold), and the combined gate score.
    A check that didn't run (baseline above 10 degrees) scores 0: it escalates nothing."""
    checks = row["gate"]["checks"]
    out = {
        name: c["value"] / c["threshold"]
        for name, c in checks.items()
        if c.get("value") is not None and c.get("threshold")
    }
    out["gate"] = max(out.values()) if out else 0.0
    return {name: out.get(name, 0.0) for name in SIGNALS}


def curve(values: np.ndarray, bad: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(threshold, escalated share, caught share) for every threshold that changes the outcome;
    a case is escalated when its value is above the threshold."""
    cuts = np.concatenate([[np.inf], np.sort(np.unique(values))[::-1], [-np.inf]])
    # a threshold just below each value escalates that value and everything above it
    escalated = np.array([(values > c).mean() if np.isfinite(c) else float(c < 0) for c in cuts])
    caught = np.array([(values[bad] > c).mean() if np.isfinite(c) else float(c < 0) for c in cuts])
    return cuts, escalated, caught


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("rows", type=Path)
    parser.add_argument("--reference", choices=["cfd", "openfoam"], default="cfd")
    parser.add_argument("--plot", type=Path)
    args = parser.parse_args()

    rows = [
        r
        for r in json.loads(args.rows.read_text())
        if r["gate"]["verdict"] != "out_of_envelope"
        and (args.reference == "cfd" or r["openfoam"].get("converged"))
    ]
    ref = np.array([r[args.reference]["cl"] for r in rows])
    err = np.abs(np.array([r["gnn"]["cl"] for r in rows]) - ref)
    bad = err > BAD_CL_ERROR
    table = {name: np.array([scores(r)[name] for r in rows]) for name in SIGNALS}
    print(
        f"{len(rows)} cases, {bad.sum()} bad (|Cl error| > {BAD_CL_ERROR} vs {args.reference}); "
        f"today's gate escalates {(table['gate'] > 1).sum()} and catches "
        f"{(table['gate'][bad] > 1).sum()} of the bad ones.\n"
    )
    print("| signal | escalated at threshold | bad caught | lowest escalation catching all bad |")
    print("|---|---|---|---|")
    curves = {}
    for name in SIGNALS:
        v = table[name]
        cuts, esc, caught = curve(v, bad)
        curves[name] = (esc, caught)
        full = esc[np.argmax(caught >= 1)] if bad.any() else 0.0
        print(
            f"| {name} | {(v > 1).sum()}/{len(v)} | {(v[bad] > 1).sum()}/{bad.sum()} "
            f"| {100 * full:.0f}% of cases |"
        )
    print("\n| case | airfoil | aoa | |Cl error| | bad | " + " | ".join(SIGNALS) + " |")
    print("|---" * (5 + len(SIGNALS)) + "|")
    for i in np.argsort(-err):
        r = rows[i]
        print(
            f"| {r['id']} | {r['airfoil']} | {r['aoa']:.1f} | {err[i]:.3f} | "
            f"{'yes' if bad[i] else ''} | "
            + " | ".join(f"{table[n][i]:.2f}" for n in SIGNALS)
            + " |"
        )
    if args.plot:
        plot(curves, table, bad, args.plot, args.reference)


def plot(curves, table, bad, path: Path, reference: str) -> None:
    """One small panel per signal (the step curves overlap too much on one axis)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    line, text, muted, grid = "#257de0", "#191919", "#666666", "#e5e5e5"
    share_bad = 100 * bad.mean()
    fig, axes = plt.subplots(2, 3, figsize=(9.6, 6.6), dpi=150, sharex=True, sharey=True)
    for ax, name in zip(axes.flat, SIGNALS, strict=True):
        ax.plot([0, 100], [0, 100], color=muted, lw=1, ls=(0, (4, 4)))
        ax.plot([0, share_bad, 100], [0, 100, 100], color=muted, lw=1, ls=(0, (1, 3)))
        esc, caught = curves[name]
        ax.step(100 * esc, 100 * caught, where="post", color=line, lw=2)
        v = table[name]
        x, y = 100 * (v > 1).mean(), 100 * (v[bad] > 1).mean() if bad.any() else 0.0
        ax.plot(x, y, "o", ms=8, color=line, mec="white", mew=2, zorder=5)
        ax.annotate(
            f"today: {x:.0f}% sent, {y:.0f}% caught",
            (x, y),
            xytext=(8, -14 if y > 50 else 8),
            textcoords="offset points",
            fontsize=8,
            color=text,
        )
        ax.set_title("combined gate" if name == "gate" else name, color=text, fontsize=10)
        ax.set_xlim(-3, 103)
        ax.set_ylim(-3, 108)
        ax.grid(color=grid, lw=0.8)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(muted)
        ax.tick_params(colors=muted, labelsize=8)
    for ax in axes[1]:
        ax.set_xlabel("cases sent to the solver (%)", color=text, fontsize=9)
    for ax in axes[:, 0]:
        ax.set_ylabel("bad answers caught (%)", color=text, fontsize=9)
    fig.suptitle(
        f"Trust gate signals: bad surrogate answers caught vs cases sent to the solver\n"
        f"{len(bad)} AirfRANS test cases, {bad.sum()} bad (|Cl error| > {BAD_CL_ERROR} vs "
        f"{reference}). Dashed: no better than random; dotted: perfect signal.",
        color=text,
        fontsize=10,
        x=0.01,
        ha="left",
    )
    fig.tight_layout()
    fig.savefig(path)
    print(f"\nplot: {path}")


if __name__ == "__main__":
    main()
