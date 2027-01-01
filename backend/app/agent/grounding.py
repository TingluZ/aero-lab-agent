"""Traceability check: every number in the agent's text must come from a tool or the user.

The model writes prose; it must not invent or compute numbers. Before an answer is accepted,
each number in it is matched against an allow-list: values that tools returned in this run
(which in turn come from stored results), stored values of the study's cases, and numbers the
user typed. A number matches if it equals an allowed value at the precision it was written
(0.512 matches 0.51238; 85 matches 84.6). Anything else fails the check, and the agent is told
which number to fix.

Tool results reach the model with floats rounded to MODEL_DIGITS significant figures
(`round_for_model`), so it quotes 1.343 rather than 1.34317566391271. Both the full and the
rounded values are allowed.

Small integers (0 to 10) pass, since prose counts things ("3 cases"). Airfoil codes like
NACA 2412 are not numbers and are removed before checking.
"""

import math
import re
from collections.abc import Iterable

_AIRFOIL = re.compile(r"\bNACA[\s-]*\d{4,5}\b", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w.])[-+−]?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?")
_MILLION = re.compile(r"^\s*(?:[Mm]illion\b|M\b(?!/))")  # "3 million", "3.2M"; not "46.8 m/s"
SMALL_INTEGERS = 10
MODEL_DIGITS = 4  # significant figures of the floats the model sees


def numbers_in(text: str) -> list[tuple[str, float, int]]:
    """(as written, value, decimals) for each number in the text."""
    text = _AIRFOIL.sub(" ", text)
    found = []
    for match in _NUMBER.finditer(text):
        raw = match.group(0)
        cleaned = raw.replace(",", "").replace("−", "-")
        try:
            value = float(cleaned)
        except ValueError:
            continue
        mantissa = cleaned.lower().split("e")[0]
        decimals = len(mantissa.split(".")[1]) if "." in mantissa else 0
        if "e" in cleaned.lower():  # 3e6: compare on significant figures
            decimals = decimals - int(cleaned.lower().split("e")[1])
        if _MILLION.match(text[match.end() :]):  # "3 million", "3.2M"
            value *= 1e6
            decimals -= 6
        found.append((raw, value, decimals))
    return found


def flatten_numbers(obj) -> Iterable[float]:
    if isinstance(obj, bool):
        return
    if isinstance(obj, int | float):
        if math.isfinite(obj):
            yield float(obj)
    elif isinstance(obj, dict):
        for value in obj.values():
            yield from flatten_numbers(value)
    elif isinstance(obj, list | tuple):
        for value in obj:
            yield from flatten_numbers(value)


def round_for_model(obj, digits: int = MODEL_DIGITS):
    """A copy of a tool result with every float rounded to `digits` significant figures.
    Integers (case ids), booleans and strings are left as they are."""
    if isinstance(obj, float):
        return float(f"{obj:.{digits}g}") if math.isfinite(obj) else obj
    if isinstance(obj, dict):
        return {key: round_for_model(value, digits) for key, value in obj.items()}
    if isinstance(obj, list | tuple):
        return [round_for_model(value, digits) for value in obj]
    return obj


def _matches(value: float, decimals: int, allowed: float) -> bool:
    tolerance = 0.5 * 10.0 ** (-decimals) * (1 + 1e-9)
    return abs(abs(value) - abs(allowed)) <= tolerance  # sign is often written as words


def ungrounded_numbers(text: str, allowed: Iterable[float]) -> list[str]:
    """Numbers in `text` that match no allowed value, as written."""
    allowed = list(allowed)
    bad = []
    for raw, value, decimals in numbers_in(text):
        if decimals == 0 and abs(value) <= SMALL_INTEGERS and value == int(value):
            continue
        if not any(_matches(value, decimals, a) for a in allowed):
            bad.append(raw)
    return bad
