"""The sensitivity limit of docs/SENSITIVITY_BOUND.md, checked on a simulated quantiser (no image tools needed).

`dist` repeats the bin rule of experiments/step15_probe_v2.py (tile_bins / outside) so that this test runs everywhere.
"""
import numpy as np

TAU = 18.954


def level(x, q, b_real):
    return np.sign(x) * np.floor(np.abs(x) / q + b_real)


def dist(D, lev, q, b):
    lo = np.where(lev > 0, (lev - b) * q, np.where(lev < 0, (lev - (1 - b)) * q, -(1 - b) * q))
    hi = np.where(lev > 0, (lev + 1 - b) * q, np.where(lev < 0, (lev + b) * q, (1 - b) * q))
    return np.maximum(0, np.maximum(lo - D, D - hi))


def width(q, b, corrected=True):
    return (max(1.0, 2 * (1 - b)) + (2 * abs(b - 0.5) if corrected else 0.0)) * q


def scores(D, r, delta, q, s, b, b_real, corrected=True):
    y = D + r
    h = np.sqrt(((dist(D, level(y, q, b_real), q, b) / s) ** 2).sum(-1))
    S = np.sqrt(((dist(D, level(y + delta, q, b_real), q, b) / s) ** 2).sum(-1))
    E = np.sqrt(((np.maximum(0, np.abs(delta) - 2 * width(q, b, corrected)) / s) ** 2).sum(-1))
    return S, E, h


def test_edited_score_is_at_least_edit_size_minus_honest_score():
    rng = np.random.default_rng(17)
    for _ in range(300):
        n = int(rng.choice([1, 2, 64]))                       # few coefficients make the bound tight
        q = rng.choice([2.0, 3.0, 8.0, 16.0, 40.0], n); s = rng.uniform(0.3, 5, n)
        b = rng.uniform(0.40, 0.60); b_real = rng.uniform(min(b, 0.5), max(b, 0.5))
        D = rng.normal(0, 60, (500, n)); r = rng.uniform(-1, 1, (500, n)) * q * rng.uniform(0, 1.5)
        delta = rng.uniform(-1, 1, (500, n)) * q * rng.uniform(0, 8)
        S, E, h = scores(D, r, delta, q, s, b, b_real)
        assert (S >= E - h - 1e-9).all()


def test_edit_above_the_limit_is_flagged_when_the_honest_copy_passes():
    rng = np.random.default_rng(18)
    hits = 0
    for _ in range(300):
        q = rng.choice([2.0, 8.0, 16.0], 64); s = rng.uniform(0.3, 3, 64); b = rng.uniform(0.44, 0.58)
        D = rng.normal(0, 60, (200, 64)); r = rng.normal(0, 1, (200, 64)) * s
        delta = np.zeros((200, 64)); delta[:, 0] = rng.choice([-1, 1], 200) * (2 * width(q[0], b) + s[0] * rng.uniform(1.0, 3.0, 200) * 2 * TAU)
        S, E, h = scores(D, r, delta, q, s, b, 0.5)
        ok = (h <= TAU) & (E > 2 * TAU)
        hits += int(ok.sum())
        assert (S[ok] > TAU).all()
    assert hits > 10000                                        # the test is not vacuous


def test_without_the_correction_the_statement_can_fail():
    """Why W' and not W: fitted b = 0.58, a tool that really rounds to nearest. One coefficient, step 16, s = 1."""
    q, s, b = np.array([16.0]), np.array([1.0]), 0.58
    D = np.array([[0.42 * 16]]); r = np.array([[(1.499 - 0.42) * 16]]); delta = np.array([[-2.99 * 16]])
    S, E, h = scores(D, r, delta, q, s, b, 0.5, corrected=False)
    assert h[0] < 1e-9 and E[0] - h[0] > S[0] + 1              # the uncorrected inequality S >= E - h is violated (15.8 against 13.4)
    S, E, h = scores(D, r, delta, q, s, b, 0.5, corrected=True)
    assert S[0] >= E[0] - h[0]
