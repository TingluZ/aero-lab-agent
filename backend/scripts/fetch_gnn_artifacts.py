"""Download the GNN's serving artifacts from the Hugging Face model repo.

    cd backend
    uv run python scripts/fetch_gnn_artifacts.py   # forces-v2 branch -> artifacts/airfrans-gnn
    uv run python scripts/fetch_gnn_artifacts.py --repo tingluzhang/airfrans-gnn --out DIR

The repo is public, so no token is needed. It holds what airfrans-fno-gnn's
scripts/export_serving.py uploads: model.pt, normaliser.npz, cases.json and cases/<id>.npz
(20 AirfRANS test simulations, used here as mesh templates). Plain HTTPS, no extra package.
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
        default="forces-v2",
        help="Hub branch: forces-v2 (default) is the model trained for lift and drag; "
        "main is the original one",
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    tree = json.loads(get(f"{HUB}/api/models/{args.repo}/tree/{args.revision}?recursive=true"))
    files = [f["path"] for f in tree if f.get("type") == "file"]
    if "model.pt" not in files:
        sys.exit(f"{args.repo} has no model.pt; files: {files}")
    for path in files:
        target = args.out / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(get(f"{HUB}/{args.repo}/resolve/{args.revision}/{path}"))
        print(f"  {path}")
    print(f"{len(files)} files in {args.out}. Set PREDICTOR=gnn (the default) to use them.")


if __name__ == "__main__":
    main()
