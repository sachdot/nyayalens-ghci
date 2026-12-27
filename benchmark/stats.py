"""Statistical helpers for the Phase 12 benchmark.

All intervals are 95% percentile intervals unless noted. The applicant profile
is the independent sampling unit. Functions return None with a reason for
unavailable statistics instead of inventing a value.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.stats import binomtest
from statsmodels.stats.multitest import multipletests

Z_95 = 1.959963984540054
DEFAULT_SEED = 42
DEFAULT_ITERATIONS = 5000


def wilson(k: int, n: int) -> list[float] | None:
    """Wilson 95% interval for one proportion with independent units."""
    if n < 2 or k < 0 or k > n:
        return None
    p = k / n
    z2 = Z_95 * Z_95
    denom = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    half = Z_95 * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denom
    return [round(max(0.0, center - half), 6), round(min(1.0, center + half), 6)]


def _profile_indices(count: int, iterations: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.integers(count, size=(iterations, count))


def cluster_bootstrap_ratio(
    numer_by_profile: list[float],
    denom_by_profile: list[float],
    seed: int = DEFAULT_SEED,
    iterations: int = DEFAULT_ITERATIONS,
) -> list[float] | None:
    """Profile-level percentile bootstrap for a pooled ratio.

    Each profile contributes numerator and denominator counts (for example two
    original requests per profile). Whole profiles are resampled together.
    """
    if iterations < 1 or len(numer_by_profile) != len(denom_by_profile):
        raise ValueError("Invalid bootstrap design")
    n = len(numer_by_profile)
    if n < 2:
        return None
    numer = np.asarray(numer_by_profile, dtype=float)
    denom = np.asarray(denom_by_profile, dtype=float)
    idx = _profile_indices(n, iterations, seed)
    resampled_denom = denom[idx].sum(axis=1)
    kept = resampled_denom > 0
    if not np.any(kept):
        return None
    values = numer[idx][kept].sum(axis=1) / resampled_denom[kept]
    low, high = np.quantile(values, [0.025, 0.975])
    return [round(float(low), 6), round(float(high), 6)]


def bootstrap_mean(
    values: list[float],
    seed: int = DEFAULT_SEED,
    iterations: int = DEFAULT_ITERATIONS,
) -> list[float] | None:
    """Profile-level percentile bootstrap for a mean over independent profiles."""
    if len(values) < 2:
        return None
    array = np.asarray(values, dtype=float)
    idx = _profile_indices(len(array), iterations, seed)
    means = array[idx].mean(axis=1)
    low, high = np.quantile(means, [0.025, 0.975])
    return [round(float(low), 6), round(float(high), 6)]


def paired_bootstrap_difference(
    left: list[float | None],
    right: list[float | None],
    seed: int = DEFAULT_SEED,
    iterations: int = DEFAULT_ITERATIONS,
) -> dict:
    """Paired profile-level bootstrap for mean(left - right) over complete pairs.

    ``None`` marks an unusable profile; the whole profile is dropped and the
    remaining profiles are resampled together, preserving pairing.
    """
    diffs = [a - b for a, b in zip(left, right) if a is not None and b is not None]
    n = len(diffs)
    result = {
        "n_paired_profiles": n,
        "estimate": round(float(np.mean(diffs)), 6) if n else None,
        "ci95": None,
        "method": "profile-level paired percentile bootstrap",
        "iterations": iterations,
        "seed": seed,
        "reason": None,
    }
    if n < 2:
        result["reason"] = "Fewer than two complete paired profiles"
        return result
    array = np.asarray(diffs, dtype=float)
    idx = _profile_indices(n, iterations, seed)
    means = array[idx].mean(axis=1)
    low, high = np.quantile(means, [0.025, 0.975])
    result["ci95"] = [round(float(low), 6), round(float(high), 6)]
    return result


def mcnemar_exact(a_only_yes: int, b_only_yes: int, a_yes_b_no: int | None = None,
                  a_no_b_yes: int | None = None) -> dict:
    """Exact paired McNemar test for two binary outcomes.

    Accepts counts as (a_only, b_only) or keyword counts. Returns p=None with a
    reason when there are no discordant pairs or for invalid negative counts.
    """
    if a_yes_b_no is not None:
        a_only_yes = a_yes_b_no
    if a_no_b_yes is not None:
        b_only_yes = a_no_b_yes
    if a_only_yes < 0 or b_only_yes < 0:
        raise ValueError("Negative discordant counts")
    discordant = a_only_yes + b_only_yes
    result = {
        "a_only_count": a_only_yes,
        "b_only_count": b_only_yes,
        "discordant": discordant,
        "p": None,
        "method": "exact two-sided conditional binomial McNemar test",
        "reason": None,
    }
    if discordant == 0:
        result["reason"] = "No discordant pairs"
        return result
    result["p"] = float(binomtest(a_only_yes, discordant, 0.5).pvalue)
    return result


def _wilcoxon_permutation_p(diffs: np.ndarray, seed: int = DEFAULT_SEED,
                            max_exact: int = 16,
                            monte_carlo: int = 20000) -> tuple[float, str]:
    n = len(diffs)
    # Average ranks of absolute differences; ties are handled without dropping them.
    order = np.argsort(np.abs(diffs), kind="mergesort")
    ranks = np.empty(n, dtype=float)
    sorted_abs = np.abs(diffs)[order]
    i = 0
    while i < n:
        j = i
        while j + 1 < n and sorted_abs[j + 1] == sorted_abs[i]:
            j += 1
        average_rank = (i + j) / 2 + 1
        ranks[order[i:j + 1]] = average_rank
        i = j + 1
    positive = diffs > 0
    observed = ranks[positive].sum()
    total = ranks.sum()
    center = total / 2
    observed_distance = abs(observed - center)
    if n <= max_exact:
        # Enumerate every sign assignment exactly.
        signs = ((np.arange(2 ** n)[:, None] >> np.arange(n)) & 1).astype(float)
        sums = signs @ ranks
        extreme = np.abs(sums - center) >= observed_distance - 1e-12
        p = float(extreme.mean())
        method = "exact sign-permutation Wilcoxon signed-rank"
    else:
        rng = np.random.default_rng(seed)
        signs = rng.integers(0, 2, size=(monte_carlo, n)).astype(float)
        sums = signs @ ranks
        extreme = np.abs(sums - center) >= observed_distance - 1e-12
        p = float((extreme.sum() + 1) / (monte_carlo + 1))
        method = "Monte Carlo sign-permutation Wilcoxon signed-rank"
    return min(1.0, p), method


def wilcoxon_signed(diffs: list[float], seed: int = DEFAULT_SEED) -> dict:
    """Paired Wilcoxon signed-rank test on score differences.

    Zero differences are dropped (wilcox method). All-zero samples and samples
    with fewer than two nonzero differences return p=None with a reason.
    Average ranks handle tied absolute differences. Small samples use exact
    sign permutations; larger samples use a seeded Monte Carlo permutation.
    """
    nonzero = [float(d) for d in diffs if d != 0 and not math.isnan(float(d))]
    n_zero = sum(d == 0 for d in diffs)
    result = {
        "n_total": len(diffs),
        "n_nonzero": len(nonzero),
        "n_zero": n_zero,
        "median_difference": float(np.median(diffs)) if diffs else None,
        "w_plus": None,
        "w_minus": None,
        "rank_biserial": None,
        "p": None,
        "method": None,
        "reason": None,
    }
    if not diffs:
        result["reason"] = "No paired score differences available"
        return result
    if not nonzero:
        result["reason"] = "All paired score differences are zero"
        return result
    if len(nonzero) < 2:
        result["reason"] = "Fewer than two nonzero score differences"
        return result
    array = np.asarray(nonzero, dtype=float)
    order = np.argsort(np.abs(array), kind="mergesort")
    ranks = np.empty(len(array), dtype=float)
    sorted_abs = np.abs(array)[order]
    i = 0
    while i < len(array):
        j = i
        while j + 1 < len(array) and sorted_abs[j + 1] == sorted_abs[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    w_plus = float(ranks[array > 0].sum())
    w_minus = float(ranks[array < 0].sum())
    p, method = _wilcoxon_permutation_p(array, seed=seed)
    result.update({
        "w_plus": w_plus,
        "w_minus": w_minus,
        "rank_biserial": round((w_plus - w_minus) / (w_plus + w_minus), 6),
        "p": p,
        "method": method,
    })
    return result


def holm(pvalues: dict[str, float | None], alpha: float = 0.05) -> list[dict]:
    """Holm step-down correction over defined tests only."""
    keys = [k for k, v in pvalues.items() if v is not None]
    adjusted: dict[str, float] = {}
    if keys:
        raw = [float(pvalues[k]) for k in keys]
        adjusted = dict(zip(keys, map(float, multipletests(raw, method="holm")[1])))
    return [
        {
            "hypothesis": k,
            "p": pvalues[k],
            "adjusted": adjusted.get(k),
            "alpha": alpha,
            "excluded": pvalues[k] is None,
            "reject": None if pvalues[k] is None else bool(adjusted[k] <= alpha),
        }
        for k in pvalues
    ]
