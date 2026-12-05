"""The four checks. Eligibility, over-income status and next-available-unit losses are computed once."""
from decimal import Decimal
from fractions import Fraction
from typing import Dict, List, Optional, Set

from .limits import (ALLOWED_DESIGNATIONS, fmt, fraction_text, limit, max_gross_rent, over_income_threshold, rent_size2,
                     unit_pct)
from .model import Project, Unit

TOLERANCE = Fraction(1, 10000)


class Finding:
    def __init__(self, subject: str, check: str, severity: str, message: str) -> None:
        self.subject = subject
        self.check = check
        self.severity = severity
        self.message = message

    def line(self, file: str) -> str:
        return "%s: %s %s %s: %s" % (file, self.subject, self.check, self.severity, self.message)


def household_limit(p: Project, u: Unit, pct: int) -> Decimal:
    return limit(p, 2 * (u.household_size or 1), pct)


def income_eligible(p: Project, u: Unit) -> bool:
    if not u.low_income or u.income_at_move_in is None:
        return False
    return u.income_at_move_in <= household_limit(p, u, unit_pct(p, u))


def over_income(p: Project, u: Unit) -> bool:
    return u.low_income and u.household_income is not None and u.household_income > over_income_threshold(p, u)


def nau_losses(p: Project) -> Dict[str, str]:
    """Unit id -> why it lost eligibility. The result does not depend on the order of the events."""
    lost: Dict[str, str] = {}
    for ev in p.events:
        new = p.unit(ev.unit)
        for c in p.units:
            if c.building != ev.building or c.id == ev.unit or not c.low_income or c.sqft < new.sqft:
                continue
            if p.deep_rent_skewed:
                pct = 40 if c.designation is None else min(40, c.designation)
            else:
                if not over_income(p, c):
                    continue
                pct = unit_pct(p, c)
            if ev.income > limit(p, 2 * ev.size, pct):
                lost.setdefault(c.id, "unit %s was re-rented to a resident with income %s above the %d%% limit" % (new.id, fmt(ev.income), pct))
    return lost


def rent_limits(p: Project) -> List[Finding]:
    out: List[Finding] = []
    for u in p.units:
        if not u.low_income:
            continue
        mx = max_gross_rent(limit(p, rent_size2(u.bedrooms), unit_pct(p, u)), p.rent_rounding)
        gross = u.tenant_rent + u.utility_allowance
        if u.stated is not None and "max_gross_rent" in u.stated:
            said = Decimal(u.stated["max_gross_rent"])
            if said != mx:
                out.append(Finding(u.id, "rent-limit", "error", "stated max_gross_rent %s, expected %s" % (fmt(said), fmt(mx))))
        if gross > mx:
            out.append(Finding(u.id, "rent-limit", "error", "gross rent %s (tenant rent %s plus utility allowance %s; rental assistance is excluded) is above the maximum %s" % (fmt(gross), fmt(u.tenant_rent), fmt(u.utility_allowance), fmt(mx))))
        out.append(Finding(u.id, "rent-limit", "info", "net tenant rent maximum %s (maximum gross rent %s less utility allowance %s)" % (fmt(mx - u.utility_allowance), fmt(mx), fmt(u.utility_allowance))))
    return out


def next_available_unit(p: Project, lost: Dict[str, str]) -> List[Finding]:
    out: List[Finding] = []
    for u in p.units:
        if not u.low_income:
            continue
        said = u.stated.get("over_income") if u.stated is not None else None
        now = over_income(p, u)
        if said is not None and said != now:
            out.append(Finding(u.id, "next-available-unit", "error", "stated over_income %s, expected %s (income %s, threshold %s)" % (str(said).lower(), str(now).lower(), fmt(u.household_income or Decimal(0)), fmt(over_income_threshold(p, u)))))
    for ev in p.events:
        out.append(Finding(ev.unit, "next-available-unit", "warn", "comparable size is approximated by floor space"))
    for uid in sorted(lost):
        out.append(Finding(uid, "next-available-unit", "info", "loses low-income status: " + lost[uid]))
    return out


def eligible_after(p: Project, lost: Dict[str, str]) -> Set[str]:
    return set(u.id for u in p.units if income_eligible(p, u) and u.id not in lost)


def set_aside(p: Project, eligible: Set[str]) -> List[Finding]:
    out: List[Finding] = []
    total = len(p.units)
    if p.election == "AIT":
        for u in p.units:
            if u.low_income and u.designation not in ALLOWED_DESIGNATIONS:
                out.append(Finding(u.id, "set-aside", "error", "designation %s is not one of 20, 30, 40, 50, 60, 70, 80" % u.designation))
        for uid in p.set_aside:
            u = p.unit(uid)
            if not u.low_income:
                out.append(Finding(uid, "set-aside", "error", "is in the set-aside group but is not a low-income unit"))
            elif uid not in eligible:
                out.append(Finding(uid, "set-aside", "error", "is in the set-aside group but is not eligible (income above its limit or lost under the next-available-unit rule)"))
        need = 25 if p.high_cost else 40
        n = len(p.set_aside)
        if n * 100 < need * total:
            out.append(Finding("project", "set-aside", "error", "set-aside group has %d of %d units, below the required %d%%" % (n, total, need)))
        out += _average(p, [uid for uid in p.set_aside if uid in eligible], "set-aside group", "set-aside")
        for uid in p.set_aside:
            if uid not in p.af_group:
                out.append(Finding(uid, "set-aside", "error", "is in the set-aside group but not in the applicable-fraction group"))
        for uid in p.af_group:
            u = p.unit(uid)
            if not u.low_income:
                out.append(Finding(uid, "set-aside", "error", "is in the applicable-fraction group but is not a low-income unit"))
            elif uid not in eligible:
                out.append(Finding(uid, "set-aside", "error", "is in the applicable-fraction group but is not eligible (income above its limit or lost under the next-available-unit rule)"))
        out += _average(p, [uid for uid in p.af_group if uid in eligible], "applicable-fraction group", "set-aside")
    else:
        pct = 20 if p.election == "20-50" else 40
        n = len(eligible)
        if n * 100 < pct * total:
            out.append(Finding("project", "set-aside", "error", "%d of %d units are eligible, below the %d%% the %s election needs" % (n, total, pct, p.election)))
    passed = not any(f.severity == "error" and f.check == "set-aside" for f in out)
    if p.stated_pass is not None and p.stated_pass != passed:
        out.append(Finding("project", "set-aside", "error", "stated set_aside_pass %s, expected %s" % (str(p.stated_pass).lower(), str(passed).lower())))
    return out


def _average(p: Project, ids: List[str], label: str, check: str) -> List[Finding]:
    ds = [p.unit(i).designation for i in ids]
    known = [d for d in ds if d is not None]
    if not known:
        return []
    avg = Fraction(sum(known), len(known))
    if avg > 60:
        return [Finding("project", check, "error", "%s averages %s%%, above 60%%" % (label, fraction_text(avg).rstrip("0").rstrip(".")))]
    return []


def applicable_fractions(p: Project, eligible: Set[str]) -> List[Finding]:
    out: List[Finding] = []
    counted = eligible if p.election != "AIT" else eligible & set(p.af_group)
    buildings: List[str] = []
    for u in p.units:
        if u.building not in buildings:
            buildings.append(u.building)
    for b in sorted(buildings):
        mine = [u for u in p.units if u.building == b]
        li = [u for u in mine if u.id in counted]
        by_units = Fraction(len(li), len(mine))
        by_space = Fraction(sum(u.sqft for u in li), sum(u.sqft for u in mine))
        frac = min(by_units, by_space)
        out.append(Finding(b, "applicable-fraction", "info", "applicable fraction %s (%d of %d units, %d of %d square feet; the smaller governs)" % (fraction_text(frac), len(li), len(mine), sum(u.sqft for u in li), sum(u.sqft for u in mine))))
        said: Optional[Fraction] = p.stated_fraction.get(b)
        if said is not None and abs(said - frac) > TOLERANCE:
            out.append(Finding(b, "applicable-fraction", "error", "stated applicable fraction %s, expected %s" % (fraction_text(said), fraction_text(frac))))
    return out


def findings(p: Project) -> List[Finding]:
    lost = nau_losses(p)
    eligible = eligible_after(p, lost)
    return rent_limits(p) + set_aside(p, eligible) + next_available_unit(p, lost) + applicable_fractions(p, eligible)
