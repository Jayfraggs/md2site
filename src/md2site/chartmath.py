"""Pure, deterministic math, scales, and fixed-decimal formatting for charts."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation

_DECIMAL_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")


@dataclass(frozen=True)
class TickScale:
    """Nice axis scale with 3..7 evenly spaced ticks."""

    ticks: tuple[Decimal, ...]
    lo: Decimal
    hi: Decimal
    step: Decimal


@dataclass(frozen=True)
class LabelLayout:
    """Deterministic category-axis label placement."""

    step: int
    rotate_deg: int


def normalize_zero(value: Decimal) -> Decimal:
    """Normalize ``-0`` / ``-0.0`` to positive ``0``."""
    if value == 0:
        return Decimal(0)
    return value


def parse_decimal(raw: str) -> Decimal:
    """Parse a finite decimal number with ``.`` as decimal separator.

    Rejects thousands separators, locale commas, non-ASCII digits, NaN, and Inf.
    """
    text = raw.strip()
    if not text or not _DECIMAL_RE.match(text):
        raise ValueError(f"Invalid numeric value: {raw!r}")
    try:
        val = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid numeric value: {raw!r}") from exc
    if not val.is_finite():
        raise ValueError(f"Non-finite numeric value: {raw!r}")
    return normalize_zero(val)


def _strip_decimal_zeros(text: str) -> str:
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("-0", "-0.", ""):
        return "0"
    return text


def fmt_coord(value: Decimal, places: int = 2) -> str:
    """Format an SVG coordinate deterministically with fixed decimal places."""
    q = Decimal(10) ** -places
    rounded = normalize_zero(value.quantize(q, rounding=ROUND_HALF_UP))
    return _strip_decimal_zeros(format(rounded, "f"))


def format_number(
    value: Decimal,
    *,
    fmt: str | None = None,
    decimals: int | None = None,
    unit: str = "",
) -> str:
    """Format a finite Decimal deterministically without scientific notation."""
    val = normalize_zero(value)
    suffix = unit
    if fmt == "percent":
        val = val * Decimal(100)
        suffix = f"%{unit}" if unit != "%" else "%"

    if fmt == "int":
        places = 0
        q = Decimal(1)
        rounded = normalize_zero(val.quantize(q, rounding=ROUND_HALF_UP))
        num_str = format(rounded, "f")
    elif fmt == "float":
        places = 2 if decimals is None else max(0, decimals)
        q = Decimal(10) ** -places
        rounded = normalize_zero(val.quantize(q, rounding=ROUND_HALF_UP))
        num_str = format(rounded, "f")
    elif decimals is not None:
        places = max(0, decimals)
        q = Decimal(10) ** -places
        rounded = normalize_zero(val.quantize(q, rounding=ROUND_HALF_UP))
        num_str = format(rounded, "f")
    elif fmt == "percent":
        q = Decimal("0.01")
        rounded = normalize_zero(val.quantize(q, rounding=ROUND_HALF_UP))
        num_str = _strip_decimal_zeros(format(rounded, "f"))
    else:
        num_str = _strip_decimal_zeros(format(val, "f"))

    if num_str.startswith("-0") and Decimal(num_str) == 0:
        num_str = num_str[1:]
    return f"{num_str}{suffix}"


def _nice_steps_around(raw_step: Decimal) -> list[Decimal]:
    """Generate candidate 1/2/5 * 10^k steps around ``raw_step``."""
    exp = raw_step.adjusted()
    candidates: list[Decimal] = []
    for k in (exp - 1, exp, exp + 1, exp + 2):
        base = Decimal(10) ** k
        for mult in (1, 2, 5):
            candidates.append(Decimal(mult) * base)
    return candidates


def compute_nice_ticks(
    vmin: Decimal,
    vmax: Decimal,
    *,
    include_zero: bool = True,
    ymin: Decimal | None = None,
    ymax: Decimal | None = None,
    target_ticks: int = 5,
) -> TickScale:
    """Compute a 1/2/5 * 10^k nice tick scale with 3..7 ticks."""
    if vmin > vmax:
        vmin, vmax = vmax, vmin

    lo = ymin if ymin is not None else (min(Decimal(0), vmin) if include_zero else vmin)
    hi = ymax if ymax is not None else (max(Decimal(0), vmax) if include_zero else vmax)

    if lo > hi:
        hi = lo + Decimal(1)

    if lo == hi:
        if lo == 0:
            lo, hi = Decimal(0), Decimal(4)
        else:
            pad = abs(lo) * Decimal("0.2")
            if ymin is None:
                lo = lo - pad
            if ymax is None:
                hi = hi + pad
            if lo == hi:
                hi = lo + Decimal(1)

    span = hi - lo
    raw_step = span / Decimal(max(2, target_ticks - 1))
    if raw_step <= 0:
        raw_step = Decimal(1)

    best: TickScale | None = None
    best_score = 999
    for step in _nice_steps_around(raw_step):
        if step <= 0:
            continue
        nice_lo = (lo / step).to_integral_value(rounding=ROUND_FLOOR) * step
        nice_hi = (hi / step).to_integral_value(rounding=ROUND_CEILING) * step
        if nice_lo == nice_hi:
            nice_hi = nice_lo + step
        count = int(((nice_hi - nice_lo) / step).to_integral_value(rounding=ROUND_HALF_UP)) + 1
        if 3 <= count <= 7:
            score = abs(count - target_ticks)
            if score < best_score:
                ticks = tuple(normalize_zero(nice_lo + step * i) for i in range(count))
                best = TickScale(
                    ticks=ticks,
                    lo=normalize_zero(nice_lo),
                    hi=normalize_zero(nice_hi),
                    step=step,
                )
                best_score = score
                if score == 0:
                    break

    if best is not None:
        return best

    # Fallback: pick smallest candidate that produces <= 7 ticks, or 5 even ticks
    for step in _nice_steps_around(raw_step):
        if step <= 0:
            continue
        nice_lo = (lo / step).to_integral_value(rounding=ROUND_FLOOR) * step
        nice_hi = (hi / step).to_integral_value(rounding=ROUND_CEILING) * step
        count = int(((nice_hi - nice_lo) / step).to_integral_value(rounding=ROUND_HALF_UP)) + 1
        if 2 <= count <= 7:
            if count == 2:
                nice_hi = nice_lo + step * 2
                count = 3
            ticks = tuple(normalize_zero(nice_lo + step * i) for i in range(count))
            return TickScale(
                ticks=ticks,
                lo=normalize_zero(nice_lo),
                hi=normalize_zero(nice_hi),
                step=step,
            )

    step = (hi - lo) / Decimal(4)
    ticks = tuple(normalize_zero(lo + step * i) for i in range(5))
    return TickScale(ticks=ticks, lo=normalize_zero(lo), hi=normalize_zero(hi), step=step)


def plan_category_labels(labels: Sequence[str], plot_width: Decimal) -> LabelLayout:
    """Choose deterministic label skip step and rotation to prevent collisions."""
    n = len(labels)
    if n <= 1:
        return LabelLayout(step=1, rotate_deg=0)

    max_len = max((len(lbl) for lbl in labels), default=1)
    est_label_px = Decimal(max_len) * Decimal("6.5") + Decimal(10)
    total_px = est_label_px * Decimal(n)

    if total_px <= plot_width:
        return LabelLayout(step=1, rotate_deg=0)

    if n <= 24 and Decimal(n) * Decimal(20) <= plot_width:
        return LabelLayout(step=1, rotate_deg=-35)

    min_slot = max(Decimal(28), min(est_label_px, Decimal(72)))
    max_labels = max(2, int((plot_width / min_slot).to_integral_value(rounding=ROUND_FLOOR)))
    step = (n + max_labels - 1) // max_labels
    rotate = -35 if max_len > 6 and n // max(1, step) > 6 else 0
    return LabelLayout(step=max(1, step), rotate_deg=rotate)
