"""Download the GNN's serving artifacts from the Hugging Face model repo.

    cd backend
    uv run python scripts/fetch_gnn_artifacts.py   # forces-v3 branch -> artifacts/airfrans-gnn
    uv run python scripts/fetch_gnn_artifacts.py --repo tingluzhang/airfrans-gnn --out DIR

The repo is public, so no token is needed. It holds what airfrans-fno-gnn's
scripts/export_serving.py uploads: model.pt, normaliser.npz, cases.json and cases/<id>.npz
(20 AirfRANS test simulations, used here as mesh templates), and for the seed ensemble
members.json and members/<i>.pt. Plain HTTPS, no extra package.

Branches: forces-v3 (default) is the model that predicts lift and drag (panel-pressure input,
freestream units, wall-shear output; decision 0022); forces-v2 the earlier lift-only model the
app can still run; main the original one. If a download stalls on Hugging Face's xet storage,
set HF_HUB_DISABLE_XET=1.
"""

import argparse
import json
import sys
import urllib.request
from pathlib import Path

HUB = "https://huggingface.co"
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "artifacts" / "airfrans-gnn"


def get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as res:  # noqa: S310 (fixed https host)
        return res.read()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default="tingluzhang/airfrans-gnn")
    parser.add_argument(
        "--revision",
        default="forces-v3",
        help="Hub branch: forces-v3 (default) predicts lift and drag; forces-v2 is the "
        "earlier lift-only model; main is the original one",
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    tree = json.loads(get(f"{HUB}/api/models/{args.repo}/tree/{args.revision}?recursive=true"))
    files = [f["path"] for f in tree if f.get("type") == "file"]
    if "model.pt" not in files:
        sys.exit(f"{args.repo} has no model.pt; files: {files}")
    # replace, never mix: a forces-v2 members/ left next to a forces-v3 model.pt would load
    for stale in ("members", "cases"):
        if (args.out / stale).is_dir():
            for f in (args.out / stale).iterdir():
                f.unlink()
    for path in files:
        target = args.out / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(get(f"{HUB}/{args.repo}/resolve/{args.revision}/{path}"))
        print(f"  {path}")
    print(f"{len(files)} files in {args.out}. Set PREDICTOR=gnn (the default) to use them.")


if __name__ == "__main__":
    main()
