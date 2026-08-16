"""Statistical honesty for comparative narrative sentences."""

from __future__ import annotations

from decimal import Decimal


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


def wide_moe(estimate: Decimal, moe: Decimal | None, *, threshold: Decimal = Decimal("0.15")) -> bool:
    if moe is None or estimate == 0:
        return False
    return abs(moe / estimate) > threshold
