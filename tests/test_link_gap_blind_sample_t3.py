import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import link_gap_blind_sample_t3 as S  # noqa: E402


def _mine():
    m = {}
    rules = ["C:B2t_x", "A:B3_onlyfit+contextthread", "B:B1_title", "C:D1_defined", "A:S1a_x", "B:B3_short_form"]
    for d in range(600, 900):
        m[(d, 10, 20, "5", None)] = ("T3" if d % 5 else "T1", "acts/X-1", [("A", rules[d % 6], "acts/X-1", "exact")])
    return m


def test_strata_cover_every_rule():
    assert S.stratum_of("C:B2t_named_twice_just_before_top") == "C_B2t_named_twice"
    assert S.stratum_of("A:B3_onlyfit+contextthread") == "A_B3_onlyfit_thread"
    assert S.stratum_of("B:B5_const_year") == "B_title_constitution"
    assert S.stratum_of("C:D1_defined") == "C_other"
    assert S.stratum_of("A:S1a_acronym_defined") == "A_other"
    assert S.stratum_of("B:B3_short_form") == "B_other"
    assert sum(c for _, _, c in S.STRATA) == 360


def test_t3_only_holdout_excluded_deterministic():
    m = _mine()
    excl = {606, 607}
    alloc = {n: 5 for n, _, _ in S.STRATA}
    a, _ = S.draw(m, excl, 3, alloc)
    b, _ = S.draw(m, excl, 3, alloc)
    assert a == b
    assert all(m[k][0] == "T3" and S.B.is_holdout(k[0]) and k[0] not in excl for k, _ in a)
    assert len({k for k, _ in a}) == len(a)
    assert len(a) == 30
    c, _ = S.draw(m, excl, 4, alloc)
    assert c != a
