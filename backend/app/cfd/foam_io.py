"""Read what OpenFOAM writes: ASCII fields, the forceCoeffs table and the solver log.

Only the small subset this app needs. Fields are written with `writeFormat ascii` (case.py), so
a field file is a header, `internalField nonuniform List<scalar|vector> N ( ... )`, and a
`boundaryField` dictionary whose patches may hold their own `value nonuniform List<...>`.
"""

import re
from pathlib import Path

import numpy as np

_LIST = re.compile(r"nonuniform\s+List<(scalar|vector)>\s*(\d+)\s*\(", re.S)
_UNIFORM = re.compile(r"uniform\s+(\([^)]*\)|[-+0-9.eE]+)")


def _parse_list(text: str, start: int, kind: str, n: int) -> tuple[np.ndarray, int]:
    """Parse n values starting just after the opening '(' at `start`. Returns (array, end)."""
    if kind == "scalar":
        end = text.index(")", start)
        values = np.array(text[start:end].split(), dtype=float)
    else:
        # vectors: n groups "(x y z)"; the list ends at the ')' after the last group
        pos, depth = start, 1
        while depth:
            c = text[pos]
            depth += (c == "(") - (c == ")")
            pos += 1
        end = pos - 1
        values = np.array(text[start:end].replace("(", " ").replace(")", " ").split(), dtype=float)
        values = values.reshape(n, 3)
    if len(values) != n:
        raise ValueError(f"expected {n} values, read {len(values)}")
    return values, end


def read_field(path: Path) -> tuple[np.ndarray | float | tuple, dict]:
    """(internal values, {patch: values}) of an ASCII volField. Uniform values come back as
    a number or a tuple; patches without a `value` entry are left out."""
    text = path.read_text()
    body_start = text.index("internalField")
    boundary_start = text.index("boundaryField", body_start)
    internal = _value_at(text, body_start, boundary_start)
    patches = {}
    for match in re.finditer(r"\n\s{4}(\w+)\s*\n\s{4}\{", text[boundary_start:]):
        name = match.group(1)
        block_start = boundary_start + match.end()
        block_end = text.index("\n    }", block_start)
        value_at = text.find(" value ", block_start, block_end)
        if value_at == -1:
            value_at = text.find("\tvalue", block_start, block_end)
        if value_at == -1:
            value_at = text.find("value", block_start, block_end)
        if value_at != -1:
            patches[name] = _value_at(text, value_at, None)
    return internal, patches


def _value_at(text: str, start: int, stop: int | None):
    nonuni = _LIST.search(text, start, stop if stop else len(text))
    uni = _UNIFORM.search(text, start, stop if stop else len(text))
    if nonuni and (not uni or nonuni.start() < uni.start()):
        values, _ = _parse_list(text, nonuni.end(), nonuni.group(1), int(nonuni.group(2)))
        return values
    if uni:
        raw = uni.group(1)
        if raw.startswith("("):
            return tuple(float(v) for v in raw[1:-1].split())
        return float(raw)
    raise ValueError("no value found")


def patch_cells(mesh_dir: Path, patch: str) -> np.ndarray:
    """Owner cell of each face of a boundary patch, from an ASCII polyMesh (owner + boundary).

    Needed for a zeroGradient patch, which OpenFOAM writes without values: there the face value
    equals the owner cell's."""
    boundary = (mesh_dir / "boundary").read_text()
    block = re.search(rf"\n\s*{patch}\s*\{{([^}}]*)\}}", boundary)
    if block is None:
        raise KeyError(f"no patch {patch!r} in {mesh_dir / 'boundary'}")
    n_faces = int(re.search(r"nFaces\s+(\d+)", block.group(1)).group(1))
    start = int(re.search(r"startFace\s+(\d+)", block.group(1)).group(1))
    text = (mesh_dir / "owner").read_text()
    body = text.index("(", text.index("}"))
    owner = np.array(text[body + 1 : text.index(")", body)].split(), dtype=np.int64)
    return owner[start : start + n_faces]


def read_force_coeffs(directory: Path) -> dict[str, np.ndarray]:
    """The forceCoeffs function object's table as {column: values}, iterations in `Time`.

    Each run writes postProcessing/forceCoeffs/<start time>/coefficient.dat (v2006+) or
    forceCoeffs.dat (older); a run continued from iteration 1000 starts a `1000` directory. The
    tables are joined in time order. The header's last comment line names the columns."""
    root = directory / "postProcessing" / "forceCoeffs"
    starts = sorted((p for p in root.glob("*") if _is_number(p.name)), key=lambda p: float(p.name))
    columns, rows = None, []
    for start in starts:
        files = sorted(start.glob("*.dat"))
        if not files:
            continue
        for line in files[0].read_text().splitlines():
            if line.startswith("#"):
                names = line[1:].split()
                if names and names[0] == "Time":
                    columns = names
                continue
            if line.strip():
                values = [float(v) for v in line.split()]
                # a continued run repeats nothing, but drop any overlap to keep Time increasing
                if rows and values[0] <= rows[-1][0]:
                    rows = [r for r in rows if r[0] < values[0]]
                rows.append(values)
    if columns is None or not rows:
        raise FileNotFoundError(f"no forceCoeffs output under {root}")
    data = np.array(rows)
    return {name: data[:, i] for i, name in enumerate(columns)}


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


_RESIDUAL = re.compile(r"Solving for (\w+), Initial residual = ([-+0-9.eE]+)")


def final_residuals(log: str) -> dict[str, float]:
    """Initial residual of each equation in the last iteration of a simpleFoam log."""
    last = log.rsplit("\nTime = ", 1)[-1]
    return {name: float(value) for name, value in _RESIDUAL.findall(last)}
