import contextlib
import io
import os
import unittest
from decimal import Decimal
from typing import Any, Dict, List, Optional

from lihtc_rent_check import cli
from lihtc_rent_check.checks import findings, nau_losses
from lihtc_rent_check.limits import limit, max_gross_rent, over_income_threshold, rent_size2, unit_pct
from lihtc_rent_check.model import InputError, Project, derive, load_file, load_project

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(os.path.dirname(HERE), "samples")
VLIL4 = "52350"


def unit(uid: str, building: str = "A", bedrooms: int = 1, sqft: int = 700, designation: Optional[int] = None,
         size: int = 2, income: str = "30000", low: bool = True, rent: str = "500", ua: str = "50", aid: str = "0",
         stated: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {"id": uid, "building": building, "bedrooms": bedrooms, "sqft": sqft, "low_income": low,
            "designation": designation, "household_size": size if low else None,
            "household_income": income if low else None, "income_at_move_in": income if low else None,
            "tenant_rent": rent, "utility_allowance": ua, "rental_assistance": aid, "stated": stated}


def make(units: List[Dict[str, Any]], election: str = "40-60", limits: Optional[Dict[str, Any]] = None,
         policy: Optional[Dict[str, Any]] = None, group: Optional[List[str]] = None, af: Optional[List[str]] = None,
         events: Optional[List[Dict[str, Any]]] = None, deep: bool = False, stated: Optional[Dict[str, Any]] = None,
         floor: Optional[Dict[str, Any]] = None) -> Project:
    pol: Dict[str, Any] = {"rent_rounding": "floor_dollar", "missing_size": "error"}
    pol.update(policy or {})
    ids = [u["id"] for u in units]
    return load_project({"policy": pol, "income_limits": limits or {"vlil_4person": VLIL4}, "floor_vlil_by_size": floor,
                         "election": election, "deep_rent_skewed": deep, "high_cost_142d6": False, "units": units,
                         "groups": {"set_aside": ids if group is None else group, "applicable_fraction": ids if af is None else af},
                         "nau_events": events or [], "stated": stated})


def texts(p: Project, check: str, severity: str) -> List[str]:
    return [f.subject + ": " + f.message for f in findings(p) if f.check == check and f.severity == severity]


def run_cli(args: List[str]) -> List[Any]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(args)
    return [code, out.getvalue(), err.getvalue()]


def ait(designations: List[int]) -> Project:
    units = [unit("U%d" % i, designation=d, income="10000") for i, d in enumerate(designations)]
    return make(units, election="AIT")


class LihtcRentCheckTests(unittest.TestCase):
    def test_vlil_family_size_round_up(self) -> None:
        got = [int(v) for v in derive(Decimal(VLIL4)).values()]
        self.assertEqual(got, [36650, 41900, 47150, 52350, 56550, 60750, 64950, 69150])

    def test_sixty_percent_rents_by_bedroom(self) -> None:
        p = make([unit("U%d" % b, bedrooms=b) for b in range(5)])
        got = [max_gross_rent(limit(p, rent_size2(u.bedrooms), unit_pct(p, u)), "floor_dollar") for u in p.units]
        self.assertEqual([int(g) for g in got], [1099, 1178, 1414, 1633, 1822])

    def test_averaging_limits_unrounded(self) -> None:
        p = make([unit("A", designation=30), unit("B", designation=70)], election="AIT")
        self.assertEqual([limit(p, 3, u.designation or 0) for u in p.units], [Decimal("23565"), Decimal("54985")])
        self.assertEqual([max_gross_rent(limit(p, 3, u.designation or 0), "floor_dollar") for u in p.units], [Decimal(589), Decimal(1374)])

    def test_divide_first_float_trap(self) -> None:
        self.assertEqual(max_gross_rent(Decimal("12400"), "floor_dollar"), Decimal(310))
        self.assertEqual(max_gross_rent(Decimal("12400"), "exact"), Decimal(310))
        self.assertEqual(max_gross_rent(Decimal("12400.5"), "floor_cent"), Decimal("310.01"))

    def test_midpoint_exact_with_unrounded_input(self) -> None:
        table = {"1": "35999", "2": "36000", "3": "40000", "4": "44000", "5": "47000", "6": "50000", "7": "53000", "8": "56000"}
        p = make([unit("A", designation=50)], election="AIT", limits={"vlil_by_size": table})
        self.assertEqual(limit(p, 3, 50), Decimal("35999.5"))
        self.assertEqual(max_gross_rent(limit(p, 3, 50), "floor_dollar"), Decimal(899))
        self.assertEqual(max_gross_rent(Decimal(36000), "floor_dollar"), Decimal(900))

    def test_assistance_excluded_ua_included(self) -> None:
        p = make([unit("A", bedrooms=0, rent="1000", ua="100", aid="500"), unit("B", bedrooms=0, rent="999", ua="100", aid="500")])
        errors = texts(p, "rent-limit", "error")
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("A: gross rent 1100 "))
        self.assertIn("B: net tenant rent maximum 999 (maximum gross rent 1099 less utility allowance 100)", texts(p, "rent-limit", "info"))
        wrong = make([unit("A", bedrooms=0, stated={"max_gross_rent": "1100"})])
        self.assertEqual(texts(wrong, "rent-limit", "error"), ["A: stated max_gross_rent 1100, expected 1099"])

    def test_bad_designation_and_average(self) -> None:
        good = ait([20, 40, 60, 80, 80])
        self.assertEqual(texts(good, "set-aside", "error"), [])
        bad = ait([30, 70, 70, 80])
        self.assertEqual(texts(bad, "set-aside", "error"), ["project: set-aside group averages 62.5%, above 60%", "project: applicable-fraction group averages 62.5%, above 60%"])
        odd = ait([55, 60])
        self.assertEqual(texts(odd, "set-aside", "error"), ["U0: designation 55 is not one of 20, 30, 40, 50, 60, 70, 80"])
        wrong = make([unit("A", designation=60)], election="AIT", stated={"set_aside_pass": False})
        self.assertEqual(texts(wrong, "set-aside", "error"), ["project: stated set_aside_pass false, expected true"])

    def test_reg_example_1_group(self) -> None:
        units = [unit("U%d" % i, designation=80 if i <= 5 else 40, income="10000") for i in range(1, 11)]
        ok = make(units, election="AIT", group=["U1", "U2", "U6", "U7"], af=[u["id"] for u in units])
        self.assertEqual(texts(ok, "set-aside", "error"), [])
        high = make(units, election="AIT", group=["U1", "U2", "U3", "U6"], af=[u["id"] for u in units])
        self.assertEqual(texts(high, "set-aside", "error"), ["project: set-aside group averages 70%, above 60%"])
        small = make(units, election="AIT", group=["U1", "U6", "U7"], af=[u["id"] for u in units])
        self.assertEqual(texts(small, "set-aside", "error"), ["project: set-aside group has 3 of 10 units, below the required 40%"])

    def test_ait_af_group_rejects_ineligible_and_averages_eligible(self) -> None:
        units = ([unit("S%d" % i, designation=60, income="30000") for i in range(4)]
                 + [unit("H%d" % i, designation=80, income="30000") for i in range(4)]
                 + [unit("L%d" % i, designation=20, income="30000") for i in range(2)])
        p = make(units, election="AIT", group=["S0", "S1", "S2", "S3"], af=[u["id"] for u in units], stated={"set_aside_pass": True})
        errs = texts(p, "set-aside", "error")
        self.assertIn("L0: is in the applicable-fraction group but is not eligible (income above its limit or lost under the next-available-unit rule)", errs)
        self.assertIn("L1: is in the applicable-fraction group but is not eligible (income above its limit or lost under the next-available-unit rule)", errs)
        self.assertIn("project: applicable-fraction group averages 70%, above 60%", errs)
        self.assertIn("project: stated set_aside_pass true, expected false", errs)

        market = ([unit("S%d" % i, designation=60, income="30000") for i in range(4)]
                  + [unit("M0", low=False, sqft=700)])
        p2 = make(market, election="AIT", group=["S0", "S1", "S2", "S3"], af=[u["id"] for u in market])
        self.assertIn("M0: is in the applicable-fraction group but is not a low-income unit", texts(p2, "set-aside", "error"))

        nau_units = ([unit("S%d" % i, sqft=700, designation=60, income="30000") for i in range(4)]
                     + [unit("H%d" % i, sqft=700, designation=80, income="30000") for i in range(2)]
                     + [dict(unit("N0", sqft=800, designation=20, income="10000"), household_income="80000"),
                        unit("R0", sqft=700, designation=60, income="30000")])
        ev = {"building": "A", "unit": "R0", "new_resident_income": "90000", "household_size": 2}
        p3 = make(nau_units, election="AIT", group=["S0", "S1", "S2", "S3"], af=["S0", "S1", "S2", "S3", "H0", "H1", "N0"], events=[ev])
        errs3 = texts(p3, "set-aside", "error")
        self.assertIn("N0: is in the applicable-fraction group but is not eligible (income above its limit or lost under the next-available-unit rule)", errs3)
        self.assertIn("project: applicable-fraction group averages 66.6667%, above 60%", errs3)

    def test_ait_over_income_uses_greater_of_60(self) -> None:
        p = make([unit("A", designation=40, size=2, income="70392"), unit("B", designation=40, size=2, income="70393")], election="AIT")
        self.assertEqual(over_income_threshold(p, p.units[0]), Decimal("70392"))
        self.assertEqual(Decimal("1.40") * limit(p, 4, 40), Decimal("46928"))
        wrong = make([unit("A", designation=40, income="70393", stated={"over_income": False})], election="AIT")
        self.assertEqual(len(texts(wrong, "next-available-unit", "error")), 1)
        right = make([unit("A", designation=40, income="70392", stated={"over_income": False})], election="AIT")
        self.assertEqual(texts(right, "next-available-unit", "error"), [])

    def test_deep_rent_skewed_170(self) -> None:
        normal = make([unit("A", size=2)])
        deep = make([unit("A", size=2)], deep=True)
        self.assertEqual(over_income_threshold(normal, normal.units[0]), Decimal("70392"))
        self.assertEqual(over_income_threshold(deep, deep.units[0]), Decimal("85476"))

    def test_nau_event_strips_status(self) -> None:
        over = unit("A1", sqft=700, income="80000")
        base = [over, unit("A2", sqft=650, income="30000"), unit("A3", sqft=900, income="30000")]
        event = {"building": "A", "unit": "A2", "new_resident_income": "90000", "household_size": 2}
        p = make(base, events=[event])
        self.assertEqual(list(nau_losses(p)), ["A1"])
        self.assertIn("A2: comparable size is approximated by floor space", texts(p, "next-available-unit", "warn"))
        low = make(base, events=[dict(event, new_resident_income="40000")])
        self.assertEqual(nau_losses(low), {})
        big = make(base, events=[dict(event, unit="A3")])
        self.assertEqual(nau_losses(big), {})
        second = {"building": "A", "unit": "A3", "new_resident_income": "95000", "household_size": 1}
        one = nau_losses(make(base, events=[event, second]))
        two = nau_losses(make(base, events=[second, event]))
        self.assertEqual(sorted(one), sorted(two))
        deep = make(base, deep=True, events=[event])
        self.assertEqual(sorted(nau_losses(deep)), ["A1", "A3"])

    def test_applicable_fraction_floor_space(self) -> None:
        sized = [unit("U%d" % i, sqft=700, income="30000") for i in range(6)] + [unit("M%d" % i, sqft=950, income="0", low=False) for i in range(4)]
        q = make(sized, stated={"applicable_fraction": {"A": "0.525"}})
        self.assertEqual(texts(q, "applicable-fraction", "error"), [])
        self.assertEqual(texts(q, "applicable-fraction", "info"), ["A: applicable fraction 0.5250 (6 of 10 units, 4200 of 8000 square feet; the smaller governs)"])
        r = make(sized, stated={"applicable_fraction": {"A": "0.6"}})
        self.assertEqual(texts(r, "applicable-fraction", "error"), ["A: stated applicable fraction 0.6000, expected 0.5250"])

    def test_bad_policy_exit_2(self) -> None:
        for pol in ({"rent_rounding": "round"}, {"missing_size": "ignore"}):
            with self.assertRaises(InputError):
                make([unit("A")], policy=pol)
        with self.assertRaises(InputError):
            make([unit("A")], election="30-70")
        with self.assertRaises(InputError):
            make([unit("A", rent=500)])
        with self.assertRaises(InputError):
            make([dict(unit("A"), household_size=None)])
        code, out, err = run_cli([os.path.join(SAMPLES, "bad_input.json")])
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("error: ") and err.endswith("a float literal is not allowed; money is a decimal string" + chr(10)))
        with self.assertRaises(InputError):
            load_file(os.path.join(SAMPLES, "bad_input.json"))

    def test_cli_clean_sample_exit_0(self) -> None:
        code, out, err = run_cli([os.path.join(SAMPLES, "clean_project.json"), os.path.join(SAMPLES, "clean_ait.json")])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("files: 2, errors: 0, warnings: 0" + chr(10)))

    def test_cli_bad_sample_exit_1(self) -> None:
        code, out, err = run_cli([os.path.join(SAMPLES, "bad_project.json")])
        self.assertEqual((code, err), (1, ""))
        for check in ("rent-limit error", "set-aside error", "next-available-unit error", "applicable-fraction error"):
            self.assertIn(" " + check + ": ", out)
        self.assertEqual(run_cli([])[0], 2)


if __name__ == "__main__":
    unittest.main()
