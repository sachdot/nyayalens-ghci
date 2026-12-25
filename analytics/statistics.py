import numpy as np
from scipy.stats import binomtest, rankdata, wilcoxon, PermutationMethod
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint


def wilson(k, n):
    return list(map(float, proportion_confint(k, n, method="wilson"))) if n >= 2 else None


def bootstrap(values, groups, seed=42, iterations=5000):
    if iterations < 1 or len(values) != len(groups):
        raise ValueError("Invalid bootstrap design")
    labels = list(dict.fromkeys(groups))
    if len(labels) < 2:
        return None
    blocks = [[v for v,g in zip(values, groups) if g == label] for label in labels]
    sample = np.random.default_rng(seed).integers(len(labels), size=(iterations,len(labels)))
    means = np.array(list(map(sum, blocks)))[sample].sum(1) / np.array(list(map(len, blocks)))[sample].sum(1)
    return np.quantile(means, [.025,.975]).tolist()


def holm(values):
    keys = [k for k,v in values.items() if v is not None]
    adjusted = dict(zip(keys, map(float, multipletests([values[k] for k in keys], method="holm")[1]))) if keys else {}
    return [dict(hypothesis=k, family="original paired contrasts", alpha=.05, p=v,
                 adjusted=adjusted.get(k), excluded=v is None) for k,v in values.items()]


def paired(pairs, independent=True):
    table = [[0,0],[0,0]]
    gaps = []
    for a,b in pairs:
        table[not a["shortlist"]][not b["shortlist"]] += 1
        gaps.append(a["score"] - b["score"])
    n = len(gaps)
    discord = table[0][1]+table[1][0]
    ok = independent and n >= 2
    p = binomtest(table[0][1], discord).pvalue if ok and discord else None
    d = np.array([x for x in gaps if x])
    w = effect = None
    if len(d):
        ranks = rankdata(abs(d))
        effect = float(np.sign(d) @ ranks / ranks.sum())
        if ok and len(d) >= 2:
            w = float(wilcoxon(d, zero_method="wilcox", method=PermutationMethod(n_resamples=2**len(d))).pvalue)
    tests = holm({"McNemar":p,"Wilcoxon":w})
    for test, reason in zip(tests, ("No discordant pairs", "Fewer than two nonzero score gaps")):
        if test["excluded"]:
            test["reason"] = reason if ok else "Insufficient independent pairs or shared clusters"
            test["reject"] = None
        else:
            test["reject"] = test["adjusted"] <= test["alpha"]
    return dict(n=n, table_A_rows_B_columns_yes_first=table, discordant=discord,
                direction="No valid pairs" if not n else "No directional discordance observed" if not discord else "See off-diagonal counts",
                median=float(np.median(gaps)) if n else None, nonzero=len(d), rank_biserial=effect,
                tests=tests)
