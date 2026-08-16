"""Statistical honesty for comparative narrative sentences."""

from __future__ import annotations

from decimal import Decimal

# Census publishes 90% MOE; SE = MOE / 1.645. CV = SE / estimate.
ACS_Z_90 = Decimal("1.645")
CV_SUPPRESS_THRESHOLD = Decimal("0.30")


def significantly_different(
    a: Decimal,
    moe_a: Decimal | None,
    b: Decimal,
    moe_b: Decimal | None,
) -> bool:
    """True when the two MOE intervals do not overlap. Missing MOE is treated as zero."""
    left = moe_a if moe_a is not None else Decimal("0")
    right = moe_b if moe_b is not None else Decimal("0")
    lo_a, hi_a = a - left, a + left
    lo_b, hi_b = b - right, b + right
    return hi_a < lo_b or hi_b < lo_a


def coefficient_of_variation(estimate: Decimal, moe: Decimal | None) -> Decimal | None:
    """CV = (MOE / 1.645) / |estimate|. None when undefined."""
    if moe is None or estimate == 0:
        return None
    return (abs(moe) / ACS_Z_90) / abs(estimate)


def wide_moe(
    estimate: Decimal,
    moe: Decimal | None,
    *,
    threshold: Decimal = CV_SUPPRESS_THRESHOLD,
) -> bool:
    """True when Census CV exceeds threshold (default 30%)."""
    cv = coefficient_of_variation(estimate, moe)
    if cv is None:
        return False
    return cv > threshold


def format_with_moe(estimate: Decimal, moe: Decimal | None) -> str:
    """Render estimate ± MOE, or a suppress reason when CV > 30%."""
    if moe is None:
        return str(estimate)
    if wide_moe(estimate, moe):
        cv = coefficient_of_variation(estimate, moe)
        pct = (cv * Decimal(100)).quantize(Decimal("0.1")) if cv is not None else "?"
        return (
            f"suppressed (CV {pct}% > 30%; estimate {estimate} ± {moe}; "
            f"sample too thin for a reliable comparison)"
        )
    return f"{estimate} ± {moe}"


def moe_of_sum(moes: list[Decimal | None]) -> Decimal | None:
    """Root-sum-square of independent count MOEs. Missing any → None."""
    if not moes or any(m is None for m in moes):
        return None
    return sum((m * m for m in moes if m is not None), Decimal("0")).sqrt()


def moe_of_ratio(
    numer: Decimal,
    moe_n: Decimal | None,
    denom: Decimal,
    moe_d: Decimal | None,
) -> Decimal | None:
    """Approximate MOE for N/D via relative-error RSS."""
    if moe_n is None or moe_d is None or numer == 0 or denom == 0:
        return None
    ratio = numer / denom
    rel = ((moe_n / numer) ** 2 + (moe_d / denom) ** 2).sqrt()
    return abs(ratio) * rel
