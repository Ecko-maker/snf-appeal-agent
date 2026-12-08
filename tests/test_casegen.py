import importlib.util
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("casegen", ROOT / "scripts" / "casegen.py")
cg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cg)


def age_on(dob: date, on: date) -> int:
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def test_default_dobs_spread_over_all_12_months_and_keep_the_stated_age():
    first_note = date(2026, 11, 10)
    dobs = [cg.dob_for(80, first_note, cg.default_birthday_offset(f"snf-{n:03d}")) for n in range(1, 55)]
    assert {d.month for d in dobs} == set(range(1, 13))
    assert all(age_on(d, first_note) == 80 for d in dobs)
    assert len({d.month for d in dobs[:12]}) >= 11  # consecutive cases already spread out


def test_offset_is_deterministic_and_in_range():
    assert cg.default_birthday_offset("snf-012") == cg.default_birthday_offset("snf-012")
    assert all(0 <= cg.default_birthday_offset(f"snf-{n:03d}") <= 364 for n in range(1, 1000))


def test_out_of_range_offset_is_refused():
    with pytest.raises(ValueError):
        cg.dob_for(80, date(2026, 11, 10), 365)
