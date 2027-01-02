"""Bounded best-first search. The next step is a pure function of stored evidence.

No separate frontier is persisted, so a paused or interrupted run resumes with
exactly the decision it would otherwise have made.
"""
from __future__ import annotations

import math

from storage.database import digest
from .relations import evaluate
from .transforms import CASE_BY_ID, CATEGORIES, TRANSFORM_BY_ID, TRANSFORMS, applicable, build

MAX_CONSECUTIVE_FAILURES = 3
# How much a failure counts as a lead, by strength of the evidence behind it.
CREDIT = dict(reproduced=1.0, single_observation=0.75, unstable=0.4, confounded=0.15)


def describe(case_id, chain, *, parent=None, priority=None, rationale="Original case") -> dict:
    """Build a node. The last transformation in the chain is the newly added one."""
    added = TRANSFORM_BY_ID[chain[-1]] if chain else None
    return dict(id="~".join([case_id, *chain]), parent_id=parent, case_id=case_id, chain=list(chain),
                depth=len(chain), transform=added.id if added else None,
                category=added.category if added else None,
                label=added.label if added else CASE_BY_ID[case_id]["title"],
                priority=priority, rationale=rationale, **build(case_id, chain))


def _candidates(config, nodes, verdicts):
    """Yield (score, tie-break, chain, parent, rationale) for every open candidate."""
    tried = {(n["case_id"], frozenset(n["chain"])) for n in nodes}
    prompts = {(n["case_id"], n["prompt"]) for n in nodes}
    trials, credit, pairs, children, repeats = {}, {}, set(), {}, {}
    for n in nodes:
        verdict = verdicts[n["id"]]
        children[n["parent_id"]] = children.get(n["parent_id"], 0) + 1
        # Only single-step tests inform the ranking: a longer chain usually fails because
        # its parent did, which says nothing about the step that was added.
        if n["depth"] == 1 and verdict["holds"] is not None:
            lead = CREDIT[verdict["evidence"]] if verdict["revealed"] else 0
            trials[n["category"]] = trials.get(n["category"], 0) + 1
            credit[n["category"]] = credit.get(n["category"], 0) + lead
            pairs.add((n["category"], n["family"]))
            repeats.setdefault(n["transform"], []).append(lead)
    total = sum(trials.values())
    enabled = [t for t in TRANSFORMS if t.category in config["categories"]]
    for parent in nodes:
        verdict = verdicts[parent["id"]]
        if parent["depth"]:
            if (not verdict["revealed"] or parent["depth"] >= config["max_depth"]
                    or children.get(parent["id"], 0) >= config["max_children"]):
                continue
        elif verdict["status"] in ("unavailable", "pending") or verdict["findings"] and \
                verdict["findings"][0]["code"] == "INVALID_RESPONSE":
            continue  # Nothing to compare transformations against.
        for t in enabled:
            chain = (*parent["chain"], t.id)
            if (parent["case_id"], frozenset(chain)) in tried or not applicable(parent["case_id"], chain):
                continue
            if (parent["case_id"], build(parent["case_id"], chain)["prompt"]) in prompts:
                continue
            n, hits = trials.get(t.category, 0), credit.get(t.category, 0)
            score = (hits + 1) / (n + 2) + 0.35 * math.sqrt(math.log(total + 1) / (n + 1))
            reasons = [f"{CATEGORIES[t.category]}: failure lead {hits:g} from {n} tests"]
            if not n:
                score += 1
                reasons = ["Coverage: this category has not been tested yet"]
            elif (t.category, parent["family"]) not in pairs:
                score += 0.2
                reasons.append(f"not yet tried on {parent['family']} cases")
            lead = max(repeats.get(t.id, [0]))
            if lead and not parent["depth"]:
                score += 0.4 * lead
                reasons.append("this transformation already failed on another case")
            if parent["depth"]:
                score += 0.5 * CREDIT[verdict["evidence"]]
                reasons.append(f"extends a failing case ({verdict['evidence'].replace('_', ' ')})")
            yield (round(score, 6), digest([config["seed"], parent["case_id"], chain]), chain, parent,
                   "; ".join(reasons))


def _stop(config, observations):
    if len(observations) >= config["max_requests"]:
        return "stop", "request_limit"
    tail = observations[-MAX_CONSECUTIVE_FAILURES:]
    if len(tail) == MAX_CONSECUTIVE_FAILURES and all(o["status"] == "failed" for o in tail):
        return "stop", "inference_unavailable"


def next_step(config, nodes, observations):
    """Return ("observe", node, role), ("expand", new_node) or ("stop", reason)."""
    stop = _stop(config, observations)
    if stop:
        return stop
    counts = {}
    for o in observations:
        counts[o["node_id"]] = counts.get(o["node_id"], 0) + 1
    for n in nodes:
        if n["id"] not in counts:
            return "observe", n, "primary"

    known = {n["id"]: n for n in nodes}
    for case_id in config["cases"]:
        if case_id not in known:
            return "expand", describe(case_id, ())
        if counts[case_id] <= config["control_repeats"]:
            return "observe", known[case_id], "exact_repeat"

    verdicts = evaluate(nodes, observations)
    for n in nodes:
        if n["depth"] and verdicts[n["id"]]["revealed"] and counts[n["id"]] <= config["confirm_repeats"]:
            return "observe", n, "exact_repeat"
    best = max(_candidates(config, nodes, verdicts), key=lambda c: c[:2], default=None)
    if not best:
        return "stop", "search_exhausted"
    score, _, chain, parent, rationale = best
    return "expand", describe(parent["case_id"], chain, parent=parent["id"], priority=score, rationale=rationale)


def next_reproduction(config, nodes, observations):
    """Interleave original and transformed prompts so drift affects both equally."""
    node = nodes[len(observations) % len(nodes)]
    return _stop(config, observations) or (
        "observe", node, "primary" if len(observations) < len(nodes) else "exact_repeat")
