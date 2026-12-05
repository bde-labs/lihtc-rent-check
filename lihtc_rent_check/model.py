"""Load and validate one project file. Every problem raises InputError (exit 2). No floats are accepted."""
import json
from decimal import ROUND_CEILING, Decimal, getcontext
from fractions import Fraction
from typing import Any, Dict, List, Optional, Tuple

getcontext().prec = 34
MAX_BYTES = 1000000
DIGITS = "0123456789"
ROUNDINGS = ("floor_dollar", "floor_cent", "exact")
ELECTIONS = ("20-50", "40-60", "AIT")
SIZES = ("1", "2", "3", "4", "5", "6", "7", "8")
FACTORS = {1: Decimal("0.70"), 2: Decimal("0.80"), 3: Decimal("0.90"), 5: Decimal("1.08"),
           6: Decimal("1.16"), 7: Decimal("1.24"), 8: Decimal("1.32")}


def derive(vlil4: Decimal) -> Dict[int, Decimal]:
    """Sizes 1 to 8 from the 4-person limit; every size other than 4 is rounded up to a multiple of 50."""
    out = {4: vlil4}
    for n, f in FACTORS.items():
        out[n] = (vlil4 * f / 50).to_integral_value(rounding=ROUND_CEILING) * 50
    return {n: out[n] for n in sorted(out)}


class InputError(Exception):
    pass


class Unit:
    def __init__(self, uid: str, building: str, bedrooms: int, sqft: int, low_income: bool, designation: Optional[int],
                 household_size: Optional[int], household_income: Optional[Decimal], income_at_move_in: Optional[Decimal],
                 tenant_rent: Decimal, utility_allowance: Decimal, rental_assistance: Decimal,
                 stated: Optional[Dict[str, Any]]) -> None:
        self.id = uid
        self.building = building
        self.bedrooms = bedrooms
        self.sqft = sqft
        self.low_income = low_income
        self.designation = designation
        self.household_size = household_size
        self.household_income = household_income
        self.income_at_move_in = income_at_move_in
        self.tenant_rent = tenant_rent
        self.utility_allowance = utility_allowance
        self.rental_assistance = rental_assistance
        self.stated = stated


class Event:
    def __init__(self, building: str, unit: str, income: Decimal, size: int) -> None:
        self.building = building
        self.unit = unit
        self.income = income
        self.size = size


class Project:
    def __init__(self) -> None:
        self.rent_rounding = "floor_dollar"
        self.vlil: Dict[int, Decimal] = {}
        self.derived = False
        self.floor: Optional[Dict[int, Decimal]] = None
        self.election = "40-60"
        self.deep_rent_skewed = False
        self.high_cost = False
        self.units: List[Unit] = []
        self.set_aside: List[str] = []
        self.af_group: List[str] = []
        self.events: List[Event] = []
        self.stated_pass: Optional[bool] = None
        self.stated_fraction: Dict[str, Fraction] = {}

    def unit(self, uid: str) -> Unit:
        for u in self.units:
            if u.id == uid:
                return u
        raise InputError("unknown unit %s" % uid)


def _obj(v: Any, keys: Tuple[str, ...], where: str) -> Dict[str, Any]:
    if not isinstance(v, dict):
        raise InputError("%s must be an object" % where)
    for k in keys:
        if k not in v:
            raise InputError("%s is missing key %s" % (where, k))
    for k in v:
        if k not in keys:
            raise InputError("%s has unknown key %s" % (where, ascii(k)))
    return v


def _sub(v: Any, allowed: Tuple[str, ...], where: str) -> Dict[str, Any]:
    if not isinstance(v, dict):
        raise InputError("%s must be null or an object" % where)
    for k in v:
        if k not in allowed:
            raise InputError("%s has unknown key %s" % (where, ascii(k)))
    return v


def _dec(v: Any, where: str) -> Decimal:
    if not isinstance(v, str) or v == "" or len(v) > 24 or v.count(".") > 1 or v[0] == "." or v[-1] == ".":
        raise InputError("%s must be a decimal string, not a number" % where)
    if any(c not in DIGITS + "." for c in v):
        raise InputError("%s must be a decimal string, not a number" % where)
    return Decimal(v)


def _int(v: Any, where: str, low: int, high: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < low or v > high:
        raise InputError("%s must be an integer from %d to %d" % (where, low, high))
    return v


def _bool(v: Any, where: str) -> bool:
    if not isinstance(v, bool):
        raise InputError("%s must be true or false" % where)
    return v


def _text(v: Any, where: str) -> str:
    if not isinstance(v, str) or v == "" or len(v) > 24 or any(ord(c) < 33 or ord(c) > 126 for c in v):
        raise InputError("%s must be 1 to 24 printable ASCII characters without spaces" % where)
    return v


def _table(v: Any, where: str) -> Dict[int, Decimal]:
    t = _obj(v, SIZES, where)
    out = {int(k): _dec(t[k], "%s.%s" % (where, k)) for k in SIZES}
    for n in range(1, 8):
        if out[n] > out[n + 1]:
            raise InputError("%s must not decrease from size %d to %d" % (where, n, n + 1))
    return out


def _ids(v: Any, where: str) -> List[str]:
    if not isinstance(v, list) or len(v) > 200:
        raise InputError("%s must be a list of at most 200 unit ids" % where)
    out = [_text(x, where) for x in v]
    if len(set(out)) != len(out):
        raise InputError("%s repeats a unit id" % where)
    return out


def _unit(v: Any, i: int, election: str) -> Unit:
    where = "units[%d]" % i
    keys = ("id", "building", "bedrooms", "sqft", "low_income", "designation", "household_size", "household_income",
            "income_at_move_in", "tenant_rent", "utility_allowance", "rental_assistance", "stated")
    u = _obj(v, keys, where)
    low = _bool(u["low_income"], where + ".low_income")
    des = u["designation"]
    if des is not None:
        des = _int(des, where + ".designation", 1, 100)
    if low and election == "AIT" and des is None:
        raise InputError("%s is low income under AIT and needs a designation" % where)
    if des is not None and (not low or election != "AIT"):
        raise InputError("%s.designation must be null unless the unit is low income under AIT" % where)
    hs = u["household_size"]
    hi = u["household_income"]
    mi = u["income_at_move_in"]
    if low:
        if hs is None:
            raise InputError("%s has no household_size (policy missing_size is error)" % where)
        if hi is None or mi is None:
            raise InputError("%s needs household_income and income_at_move_in" % where)
    hs = None if hs is None else _int(hs, where + ".household_size", 1, 8)
    st = u["stated"]
    if st is not None:
        st = _sub(st, ("max_gross_rent", "over_income"), where + ".stated")
        if "max_gross_rent" in st:
            _dec(st["max_gross_rent"], where + ".stated.max_gross_rent")
        if "over_income" in st:
            _bool(st["over_income"], where + ".stated.over_income")
    return Unit(_text(u["id"], where + ".id"), _text(u["building"], where + ".building"),
                _int(u["bedrooms"], where + ".bedrooms", 0, 5), _int(u["sqft"], where + ".sqft", 1, 10000000), low, des, hs,
                None if hi is None else _dec(hi, where + ".household_income"),
                None if mi is None else _dec(mi, where + ".income_at_move_in"),
                _dec(u["tenant_rent"], where + ".tenant_rent"), _dec(u["utility_allowance"], where + ".utility_allowance"),
                _dec(u["rental_assistance"], where + ".rental_assistance"), st)


def load_project(data: Any) -> Project:
    d = _obj(data, ("policy", "income_limits", "floor_vlil_by_size", "election", "deep_rent_skewed", "high_cost_142d6",
                    "units", "groups", "nau_events", "stated"), "project")
    p = Project()
    pol = _obj(d["policy"], ("rent_rounding", "missing_size"), "policy")
    if pol["rent_rounding"] not in ROUNDINGS:
        raise InputError("policy.rent_rounding must be one of %s" % ", ".join(ROUNDINGS))
    if pol["missing_size"] != "error":
        raise InputError("policy.missing_size must be error")
    p.rent_rounding = pol["rent_rounding"]
    if d["election"] not in ELECTIONS:
        raise InputError("election must be one of %s" % ", ".join(ELECTIONS))
    p.election = d["election"]
    il = d["income_limits"]
    if isinstance(il, dict) and list(il.keys()) == ["vlil_4person"]:
        p.vlil = derive(_dec(il["vlil_4person"], "income_limits.vlil_4person"))
        p.derived = True
    else:
        p.vlil = _table(_obj(il, ("vlil_by_size",), "income_limits")["vlil_by_size"], "income_limits.vlil_by_size")
    if d["floor_vlil_by_size"] is not None:
        p.floor = _table(d["floor_vlil_by_size"], "floor_vlil_by_size")
    p.deep_rent_skewed = _bool(d["deep_rent_skewed"], "deep_rent_skewed")
    p.high_cost = _bool(d["high_cost_142d6"], "high_cost_142d6")
    units = d["units"]
    if not isinstance(units, list) or not 1 <= len(units) <= 200:
        raise InputError("units must be a list of 1 to 200 units")
    p.units = [_unit(u, i, p.election) for i, u in enumerate(units)]
    if len(set(u.id for u in p.units)) != len(p.units):
        raise InputError("units repeats an id")
    g = _obj(d["groups"], ("set_aside", "applicable_fraction"), "groups")
    p.set_aside = _ids(g["set_aside"], "groups.set_aside")
    p.af_group = _ids(g["applicable_fraction"], "groups.applicable_fraction")
    for uid in p.set_aside + p.af_group:
        p.unit(uid)
    evs = d["nau_events"]
    if not isinstance(evs, list) or len(evs) > 50:
        raise InputError("nau_events must be a list of at most 50 events")
    for i, e in enumerate(evs):
        eo = _obj(e, ("building", "unit", "new_resident_income", "household_size"), "nau_events[%d]" % i)
        unit = p.unit(_text(eo["unit"], "nau_events[%d].unit" % i))
        if unit.building != _text(eo["building"], "nau_events[%d].building" % i):
            raise InputError("nau_events[%d] unit is not in that building" % i)
        p.events.append(Event(unit.building, unit.id, _dec(eo["new_resident_income"], "nau_events[%d].new_resident_income" % i),
                              _int(eo["household_size"], "nau_events[%d].household_size" % i, 1, 8)))
    if d["stated"] is not None:
        s = _sub(d["stated"], ("set_aside_pass", "applicable_fraction"), "stated")
        if "set_aside_pass" in s:
            p.stated_pass = _bool(s["set_aside_pass"], "stated.set_aside_pass")
        buildings = set(u.building for u in p.units)
        if "applicable_fraction" in s:
            af = s["applicable_fraction"]
            if not isinstance(af, dict):
                raise InputError("stated.applicable_fraction must be an object")
            for b, val in af.items():
                if b not in buildings:
                    raise InputError("stated.applicable_fraction names an unknown building %s" % ascii(b))
                p.stated_fraction[b] = Fraction(_dec(val, "stated.applicable_fraction"))
    return p


def load_file(path: str) -> Project:
    try:
        with open(path, "rb") as fh:
            raw = fh.read(MAX_BYTES + 1)
    except OSError:
        raise InputError("cannot read file")
    if len(raw) > MAX_BYTES:
        raise InputError("larger than %d bytes" % MAX_BYTES)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("not valid UTF-8")
    return load_text(text)


def load_text(text: str) -> Project:
    try:
        data = json.loads(text, parse_float=_no_float, parse_constant=_no_float)
    except (ValueError, RecursionError):
        raise InputError("invalid JSON")
    return load_project(data)


def _no_float(text: str) -> Any:
    raise InputError("a float literal is not allowed; money is a decimal string")
