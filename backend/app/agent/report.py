"""Numbers the user sees are computed here, from stored results, never by the LLM.

`case_row` turns one stored case into a flat row (Cl, Cd, L/D, Reynolds number, trust, and
whether its drag is validated).
`compare` derives everything a comparison needs (differences, best L/D, lift slope), so when
the agent says "4412 gives 0.21 more lift", 0.21 was subtracted by this code, not by the model.
"""

from collections import defaultdict
from itertools import combinations

from app.models.case import Case
from app.surrogate.envelope import CHORD, NU


def case_row(case: Case) -> dict:
    result = case.results[-1]  # newest: the solver's result, once it exists, comes last
    return {
        "case_id": case.id,
        "airfoil": case.airfoil,
        "aoa_deg": case.aoa_deg,
        "u_inf": case.u_inf,
        "reynolds": round(case.u_inf * CHORD / NU),
        "cl": result.cl,
        "cd": result.cd,
        "l_over_d": result.cl / result.cd if result.cd else None,
        "source": result.source,
        # predicted | verifying (solver check queued or running) | verified | verify_failed
        "status": case.status,
        **trust_summary(case.trust),
    }


def trust_summary(trust: dict) -> dict:
    """The trust gate's verdict in the few fields the agent and the table need.

    Rows stored before the gate existed only have in_envelope and string reasons."""
    reasons = trust.get("reasons", [])
    failed = [
        r["detail"] if isinstance(r, dict) else str(r)
        for r in reasons
        if not (isinstance(r, dict) and r.get("passed"))
    ]
    in_envelope = bool(trust.get("in_envelope", False))
    drag = trust.get("drag", {})
    return {
        "in_envelope": in_envelope,
        "trust_verdict": trust.get("verdict", "trusted" if in_envelope else "out_of_envelope"),
        "trust_score": trust.get("score"),
        "trust_reasons": failed,
        # the verdict is about lift; drag has its own flag, set once a solver result exists
        "drag_validated": bool(drag.get("validated", False)),
        "drag_note": drag.get("detail"),
    }


def drag_notes(rows: list[dict]) -> list[str]:
    return sorted(
        {r["drag_note"] for r in rows if not r.get("drag_validated") and r.get("drag_note")}
    )


def without_note(rows: list[dict]) -> list[dict]:
    """Rows for the LLM: the drag note goes once per tool result (drag_notes), not per row.

    drag_validated is kept only when it is false. Validated drag is the normal case for a
    trusted forces-v3 answer and needs no remark; a flag that is there invites the model to
    report it ("drag is validated"), which reads oddly next to "this case is trusted"."""
    return [
        {k: v for k, v in r.items() if k != "drag_note" and not (k == "drag_validated" and v)}
        for r in rows
    ]


def compare(rows: list[dict]) -> dict:
    """Per-airfoil summary plus pairwise differences at matching angle and speed."""
    by_foil: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_foil[row["airfoil"]].append(row)

    summary = {}
    for foil, foil_rows in by_foil.items():
        foil_rows.sort(key=lambda r: r["aoa_deg"])
        best = max(foil_rows, key=lambda r: r["l_over_d"] or float("-inf"))
        entry = {
            "n_cases": len(foil_rows),
            "best_l_over_d": best["l_over_d"],
            "best_l_over_d_aoa_deg": best["aoa_deg"],
            "cl_max_in_set": max(r["cl"] for r in foil_rows),
        }
        if len(foil_rows) >= 2 and foil_rows[-1]["aoa_deg"] != foil_rows[0]["aoa_deg"]:
            first, last = foil_rows[0], foil_rows[-1]
            entry["lift_slope_per_deg"] = (last["cl"] - first["cl"]) / (
                last["aoa_deg"] - first["aoa_deg"]
            )
        summary[foil] = entry

    differences = []
    for a, b in combinations(sorted(by_foil), 2):
        index_b = {(r["aoa_deg"], r["u_inf"]): r for r in by_foil[b]}
        for ra in by_foil[a]:
            rb = index_b.get((ra["aoa_deg"], ra["u_inf"]))
            if rb is None:
                continue
            diff = {"airfoil_a": a, "airfoil_b": b, "aoa_deg": ra["aoa_deg"], "u_inf": ra["u_inf"]}
            for key in ("cl", "cd", "l_over_d"):
                va, vb = ra[key], rb[key]
                if va is None or vb is None:
                    continue
                diff[f"{key}_b_minus_a"] = vb - va
                diff[f"{key}_change_pct"] = (vb - va) / abs(va) * 100 if va else None
            differences.append(diff)
    out = {"per_airfoil": summary, "differences": differences}
    if notes := drag_notes(rows):  # best L/D and Cd differences rest on drag: say so next to them
        out["drag_note"] = notes
    return out
