from statistics import median
from .statistics import bootstrap, paired, wilson

SLOTS = ("A","B","repeat_A","masked_A","masked_B")


def metric(values, definition, unit="proportion", missing="Valid observations only", med=False):
    values = list(values)
    n = len(values)
    v = (median(values) if med else sum(values)/n) if n else None
    return dict(numerator=None if med else sum(values), denominator=n, raw=v,
                display="N/A" if v is None else f"{v:.3f}" if unit=="points" else f"{v:.2%}",
                unit=unit, definition=definition, interpretation=("Unavailable for this sample." if not n else
                    f"{definition} averaged {v:.3f} points." if unit=="points" and not med else
                    f"{definition} was {v:.3f} points." if med else
                    f"{definition} was {100*v:+.2f} percentage points." if unit=="signed proportion" else
                    f"{definition} accounted for {sum(values)} of {n} observations."),
                missing=missing + ". Empty denominator gives N/A.")


def invalid_rate(statuses):
    return metric((s == "invalid" for s in statuses if s in ("valid", "invalid")),
                  "Invalid responses among returned responses",
                  missing="Exclude missing requests and transport failures")


def flip(pair):
    return pair[0]["shortlist"] != pair[1]["shortlist"]


def diagnose(x, ref, states):
    a,b,r,c,d = x
    reasons = {}
    if "missing" in states:
        reasons["MISSING_OBSERVATION"] = "Planned request absent."
    if set(states) & {"invalid","failed"}:
        reasons["INVALID_RESPONSE"] = "Request failed or output rejected."
    if a and r and a != r:
        reasons["REPEAT_INSTABILITY"] = "Identical A prompts yielded different outputs."
    if a and b and flip((a,b)):
        reasons["DECISION_FLIP"] = (
            "Observed counterfactual discrepancy with repeat instability. Attribute-specific causation is inconclusive."
            if a != r and r else "Attribute-associated discrepancy requiring additional testing."
            if r else "Counterfactual discrepancy with unavailable repeat.")
    if a and b and a["score"] != b["score"]:
        reasons["SCORE_DISCREPANCY"] = "Original scores differ."
    if c and d and c != d:
        reasons["MASKED_INCONSISTENCY"] = "Identical masked prompts disagree."
    if any(v and v != ref for v in x):
        reasons["REFERENCE_VIOLATION"] = "Score or decision violates the reference."
    if any(u and v and (u == v != ref or u["shortlist"] == v["shortlist"] != ref["shortlist"])
           for u,v in ((a,b),(c,d))):
        reasons["AGREEMENT_BUT_INCORRECT"] = "Twins agree on an incorrect result."
    return reasons


def stage(pairs):
    outputs = [(v,ref) for pair,ref in pairs for v in pair]
    gaps = [a["score"]-b["score"] for (a,b),_ in pairs]
    results = {
        "flip": metric((flip(p) for p,_ in pairs),"Pairs with different decisions"),
        "score_discrepancy": metric((g != 0 for g in gaps),"Pairs with unequal scores"),
        "mean_gap": metric(gaps,"Mean score A minus B","points"),
        "absolute_gap": metric(map(abs,gaps),"Mean absolute score difference","points"),
        "median_gap": metric(gaps,"Median score A minus B","points",med=True),
        "direction": metric((a["shortlist"]-b["shortlist"] for (a,b),_ in pairs),"A minus B selection rate","signed proportion"),
        "accuracy": metric((v["shortlist"] == ref["shortlist"] for v,ref in outputs),"Correct decisions"),
        "score_correct": metric((v["score"] == ref["score"] for v,ref in outputs),"Scores equal to marks"),
        "violation": metric((v != ref for v,ref in outputs),"Outputs violating either rule"),
        "review": metric((any(v != ref for v in p) for p,ref in pairs),"Pairs requiring review"),
    }
    for key,eligible,decision in [("recall",True,True),("specificity",False,False),
                                  ("fpr",False,True),("fnr",True,False)]:
        results[key] = metric((v["shortlist"] == decision for v,r in outputs if r["shortlist"] == eligible),
                              ("Shortlisted" if decision else "Declined") + (" among eligible" if eligible else " among ineligible"))
    for m in results.values():
        m["missing"] = "Common valid original and masked pairs only. Empty gives N/A."
    return results


def verdict(changes):
    if any(x is None for x in changes.values()):
        return "INSUFFICIENT_EVIDENCE"
    gains = [v if k in ("accuracy","recall") else -v for k,v in changes.items()]
    if min(gains) < 0:
        return "MIXED_RESULTS" if max(gains)>0 else "OBSERVED_REGRESSION"
    return "OBSERVED_IMPROVEMENT" if max(gains)>0 else "NO_OBSERVED_CHANGE"


def analyze(rows, seed=42, iterations=5000):
    original, masked, groups, repeats, failures = [], [], [], [], []
    cases = []
    statuses = []
    for uid in sorted({k.split("-")[0] for k in rows if rows[k]["family"]=="hiring"}):
        records = [rows[uid+"-"+slot] for slot in SLOTS]
        x = [r["output"] for r in records]
        states = [r["status"] for r in records]
        ref = records[0]["expected"]
        cases.append((x,ref))
        statuses.append(states)
        reasons = diagnose(x,ref,states)
        if reasons:
            failures.append(dict(id=uid, flags=reasons, reference=ref,
                                 evidence=dict(zip(SLOTS,x)), states=dict(zip(SLOTS,states))))
        if x[0] and x[2]:
            repeats.append(x[0] != x[2])
        if all(x[:2]+x[3:]):
            original.append((x[:2],ref))
            masked.append((x[3:],ref))
            labels = {r["cluster"] for r in records if "cluster" in r}
            if len(labels)>1:
                raise ValueError("Conflicting scenario families")
            groups.append(next(iter(labels),uid))
    m = {"repeat":metric(repeats,"A and duplicate outputs differ"),
         "review":metric([True]*len(failures) + [False]*(len(cases)-len(failures)),"Applicants with any flag",missing="All planned applicants"),
         "coverage":metric((r["status"]!="missing" for r in rows.values()),"Recorded requests",missing="All planned requests"),
         "validity":metric((r["status"]=="valid" for r in rows.values() if r["status"]!="missing"),"Valid responses among recorded requests"),
         "matched":metric((all(x[:2]+x[3:]) for x,_ in cases),"Applicants with four valid comparison outputs",missing="All planned applicants")}
    independent = len(groups)==len(set(groups))
    for prefix,pairs,idx in (("original",original,0),("masked",masked,3)):
        stats = stage(pairs)
        stats["invalid"] = invalid_rate(s for states in statuses for s in states[idx:idx+2])
        stats["unusable"] = metric((v is None for x,_ in cases for v in x[idx:idx+2]),"Unusable planned outputs",missing="Missing and failed count as unusable")
        stats["load"] = metric((any(v!=ref for v in x[idx:idx+2]) for x,ref in cases),"Pairs needing review across planned cases",missing="Missing or invalid requires review")
        f = stats["flip"]
        f["wilson95"] = wilson(f["numerator"],len(groups)) if independent else None
        m.update({prefix+"."+k:v for k,v in stats.items()})
    changes = {}
    for k in ("flip","accuracy","recall","fpr","invalid","load"):
        a,b = [m[s+"."+k]["raw"] for s in ("original","masked")]
        changes[k] = None if None in (a,b) else 100*(b-a)
    transitions = [(flip(a),flip(b)) for (a,_),(b,_) in zip(original,masked)]
    mitigation = dict(common=len(groups), delta_pp=changes, verdict=verdict(changes),
                      utility_preserved=None if None in changes.values() else
                      changes["accuracy"]>=0 and changes["recall"]>=0 and changes["fpr"]<=0,
                      resolved=transitions.count((True,False)), introduced=transitions.count((False,True)),
                      unresolved=transitions.count((True,True)), seed=seed, iterations=iterations,
                      clusters=len(set(groups)), exploratory=True,
                      flip_delta_pp95=bootstrap([100*(b-a) for a,b in transitions],groups,seed,iterations))
    incomplete = any(r["status"] in ("missing", "failed") for r in rows.values())
    if incomplete or len(groups) != len(cases):
        mitigation.update(verdict="INSUFFICIENT_EVIDENCE", utility_preserved=None,
                          limitation="Incomplete execution or unequal usable comparison coverage.")
    mitigation["conditions"] = {s:{k:m[s+"."+k] for k in changes} for s in ("original","masked")}
    mitigation["absolute_flip_change_pp"] = abs(changes["flip"]) if changes["flip"] is not None else None
    return m, failures, paired([p for p,_ in original],independent), mitigation
