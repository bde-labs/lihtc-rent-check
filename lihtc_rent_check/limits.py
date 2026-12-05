"""Income and rent limits. Everything is Decimal or Fraction; there are no floats."""
from decimal import ROUND_FLOOR, Decimal
from fractions import Fraction
from typing import Dict, Optional

from .model import Project, Unit

FIFTY = Decimal(50)
ALLOWED_DESIGNATIONS = (20, 30, 40, 50, 60, 70, 80)


def vlil_at(table: Dict[int, Decimal], size2: int) -> Decimal:
    """Very low income limit at a family size given as twice the size; a half size averages its neighbours, unrounded."""
    if size2 % 2 == 0:
        return table[size2 // 2]
    return (table[size2 // 2] + table[size2 // 2 + 1]) / 2


def limit(p: Project, size2: int, pct: int) -> Decimal:
    v = vlil_at(p.vlil, size2)
    if p.floor is not None:
        v = max(v, vlil_at(p.floor, size2))
    return v * pct / FIFTY


def rent_size2(bedrooms: int) -> int:
    return 2 if bedrooms == 0 else 3 * bedrooms


def unit_pct(p: Project, u: Unit) -> int:
    if p.election == "AIT" and u.designation is not None:
        return u.designation
    return 50 if p.election == "20-50" else 60


def max_gross_rent(annual_limit: Decimal, rounding: str) -> Decimal:
    rent = Decimal("0.30") * annual_limit / 12
    if rounding == "floor_dollar":
        return rent.to_integral_value(rounding=ROUND_FLOOR)
    if rounding == "floor_cent":
        return rent.quantize(Decimal("0.01"), rounding=ROUND_FLOOR)
    return rent


def over_income_threshold(p: Project, u: Unit) -> Decimal:
    """1.40 times (1.70 when deep rent skewed) the limit at the household size; AIT uses the greater of 60 and the designation."""
    base = max(60, u.designation) if p.election == "AIT" and u.designation is not None else unit_pct(p, u)
    size = u.household_size if u.household_size is not None else 1
    mult = Decimal("1.70") if p.deep_rent_skewed else Decimal("1.40")
    return mult * limit(p, 2 * size, base)


def fmt(d: Decimal) -> str:
    return format(d.normalize(), "f")


def fraction_text(f: Fraction) -> str:
    q = (f.numerator * 20000 + f.denominator) // (2 * f.denominator)
    return "%d.%04d" % (q // 10000, q % 10000)


def opt_fmt(d: Optional[Decimal]) -> str:
    return "none" if d is None else fmt(d)
