# lihtc-rent-check

Recheck made-up affordable-housing rent limits and applicable fractions from local JSON.

[![Checks](https://github.com/bde-labs/lihtc-rent-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/lihtc-rent-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a file on your machine.
uvx --from git+https://github.com/bde-labs/lihtc-rent-check lihtc-rent-check path/to/project.json

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/lihtc-rent-check
lihtc-rent-check path/to/project.json

# Or clone the repository and run the module
git clone https://github.com/bde-labs/lihtc-rent-check.git && cd lihtc-rent-check
python3 -B -m lihtc_rent_check samples/clean_project.json
```

A clean run of `samples/clean_project.json` ends with:

```
samples/clean_project.json: A1 rent-limit info: net tenant rent maximum 1039 (maximum gross rent 1099 less utility allowance 60)
samples/clean_project.json: A2 rent-limit info: net tenant rent maximum 1118 (maximum gross rent 1178 less utility allowance 60)
samples/clean_project.json: A3 rent-limit info: net tenant rent maximum 1354 (maximum gross rent 1414 less utility allowance 60)
samples/clean_project.json: A4 rent-limit info: net tenant rent maximum 1573 (maximum gross rent 1633 less utility allowance 60)
samples/clean_project.json: A5 rent-limit info: net tenant rent maximum 1354 (maximum gross rent 1414 less utility allowance 60)
samples/clean_project.json: A applicable-fraction info: applicable fraction 0.5000 (5 of 10 units, 3650 of 6650 square feet; the smaller governs)
files: 1, errors: 0, warnings: 0
```

An offline recheck of made-up affordable-housing project files against IRC section 42 and its regulations. It reads one JSON file (a synthetic HUD-style income-limit table plus a synthetic rent roll) and recomputes what a compliance spreadsheet says. It is an engineering checker and a teaching and regression aid on made-up data, not tax or legal advice. No real properties, tenants or HUD downloads; no network. Money is always a decimal string and the code uses `decimal.Decimal` and `fractions.Fraction`, never floats.

## Run

    python3 -B -m lihtc_rent_check FILE...
    bash check

Output is one line per finding, `FILE: UNIT-OR-BUILDING CHECK-ID SEVERITY: message`, then `files: F, errors: X, warnings: W`. Exit 0 when no finding is an error, 1 when any is, 2 for bad input or usage: invalid JSON, a float literal or number in a money field, an unknown policy or election, an unknown or missing key, or a low-income unit with no household size. An argument starting with `--`, an empty argument or no file also exits 2.

## Checks

1. `rent-limit` (IRC 42(g)(2)(A) to (C); Rev. Rul. 2020-4): with only `vlil_4person`, sizes 1 to 8 use the factors 0.70, 0.80, 0.90, 1, 1.08, 1.16, 1.24 and 1.32 and every size but 4 is rounded up to a multiple of 50. The limit for designation P and size n is `VLIL(n) x P / 50`, unrounded. A studio is size 1, b bedrooms are size 1.5 x b, and a half size averages its two neighbours without rounding. When `floor_vlil_by_size` is given the larger limit wins. Maximum gross rent is 0.30 x limit / 12, rounded per `policy.rent_rounding`. Gross rent is tenant rent plus utility allowance; rental assistance is excluded. Elections 20-50 and 40-60 use 50 or 60 for every low-income unit.
2. `set-aside` (IRC 42(g)(1); 26 CFR 1.42-19): under AIT every designation must be 20, 30, 40, 50, 60, 70 or 80; the set-aside group needs every unit low income and eligible (income at move-in at or below its limit, and not stripped by check 3), an average designation of at most 60, and at least 40 percent of all units (25 percent when `high_cost_142d6`); the applicable-fraction group must contain it and also average at most 60. Under 20-50 and 40-60 the eligible units must be at least 20 or 40 percent of all units. Any set-aside error makes the computed pass false.
3. `next-available-unit` (IRC 42(g)(2)(D); 26 CFR 1.42-15): a low-income unit is over income above 1.40 (1.70 when `deep_rent_skewed`) times the limit at its household size; under AIT the base is the greater of 60 and its designation. A `nau_events` entry re-rents a unit; an over-income unit in the same building that is at least as large (floor space) loses eligibility when the new resident's income is above the unit's own limit (its election or designation percent) at the new household size. For deep rent skewed projects any low-income unit is tested against 40 percent (AIT: the lesser of 40 and the designation). Event order does not matter. Every event gets a warning that comparable size is approximated by floor space.
4. `applicable-fraction` (IRC 42(c)(1)): per building, the smaller of eligible low-income units over all units and their floor space over all floor space, as an exact fraction, counting units whether or not occupied. Under AIT only the applicable-fraction group counts. A stated value more than 0.0001 away is an error.

## Policy inputs

`rent_rounding` is `floor_dollar`, `floor_cent` or `exact` (agency practice, not statute); `missing_size` is `error`.

## Limits

Not modelled: deriving HUD limits from median family income, utility-allowance methods, tenant certification, qualified basis and credit amounts, the compliance period, recapture, and real HUD data. The prior-art MIT rent-quoting desk (Allspecs-yoda/lihtc-mtsp-rent-desk) quotes real rents; this tool does not copy it.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/lihtc-rent-check/issues) or start a [discussion](https://github.com/bde-labs/lihtc-rent-check/discussions). Run `bash check` from the repository root to verify all tests offline.
