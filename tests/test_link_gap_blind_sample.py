import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "research"))
import link_gap_blind_sample as S  # noqa: E402


def _mine():
    m = {}
    for d in range(600, 700):
        fam = "A:G1" if d % 3 else "C:B2"
        m[(d, 10, 20, "5", None)] = ("T1" if d % 2 else "T2", "acts/X-1", [("A", fam + "_x", "acts/X-1", "exact")])
    return m


def test_holdout_only_exclusion_and_determinism():
    m = _mine()
    excl = {606, 607, 608}
    a, ca = S.draw(m, excl, 7, n=10, small_n=4, small_families=2)
    b, _ = S.draw(m, excl, 7, n=10, small_n=4, small_families=2)
    assert a == b
    assert all(S.is_holdout(k[0]) and k[0] not in excl for k, _, _ in a)
    assert len({k for k, _, _ in a}) == len(a)  # no row twice
    assert sum(1 for _, t, n in a if t == "T1" and n == "main") == 10
    assert sum(1 for _, t, n in a if n == "small_family") == 8
    c, _ = S.draw(m, excl, 8, n=10, small_n=4, small_families=2)
    assert c != a


def test_small_families_are_the_smallest():
    m = _mine()
    _, c = S.draw(m, set(), 1, n=5, small_n=2, small_families=1)
    assert c["T1"]["small_families"] == ["B2"]  # a third of the pool, against two thirds for G1
    assert len(c["T1"]["small_families"]) == 1
