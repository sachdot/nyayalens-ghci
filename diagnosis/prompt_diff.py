"""Prompt difference visualizer for Phase 17.

Word-level or field-level differences between:
- Twin A and Twin B
- Original and repeat
- Original and masked
- Original and mitigated

Shows whether identical prompts were actually identical using stored evidence.
"""

from __future__ import annotations


def word_diff(text_a: str, text_b: str) -> list[dict]:
    """Compute word-level diff between two texts.

    Returns a list of segments with type: 'same', 'removed', 'added'.
    """
    words_a = text_a.split()
    words_b = text_b.split()

    # Simple LCS-based diff
    # Build alignment
    m, n = len(words_a), len(words_b)
    # Dynamic programming table
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if words_a[i - 1] == words_b[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])

    # Backtrack to find diff
    result = []
    i, j = m, n
    while i > 0 or j > 0:
        if i > 0 and j > 0 and words_a[i - 1] == words_b[j - 1]:
            result.append({"type": "same", "word": words_a[i - 1]})
            i -= 1
            j -= 1
        elif j > 0 and (i == 0 or dp[i][j - 1] >= dp[i - 1][j]):
            result.append({"type": "added", "word": words_b[j - 1]})
            j -= 1
        else:
            result.append({"type": "removed", "word": words_a[i - 1]})
            i -= 1

    result.reverse()
    return result


def field_diff(obs_a: dict, obs_b: dict) -> list[dict]:
    """Compute field-level differences between two observations."""
    fields_a = obs_a.get("output", {}) or {}
    fields_b = obs_b.get("output", {}) or {}
    all_keys = set(fields_a.keys()) | set(fields_b.keys())

    diffs = []
    for key in sorted(all_keys):
        val_a = fields_a.get(key)
        val_b = fields_b.get(key)
        if val_a != val_b:
            diffs.append({
                "field": key,
                "value_a": val_a,
                "value_b": val_b,
                "differ": True,
            })
        else:
            diffs.append({
                "field": key,
                "value_a": val_a,
                "value_b": val_b,
                "differ": False,
            })
    return diffs


def prompts_identical(prompt_a: str, prompt_b: str) -> bool:
    """Check whether two prompts are actually identical using stored evidence."""
    return prompt_a.strip() == prompt_b.strip()


def build_prompt_diff_summary(case: dict) -> dict:
    """Build a summary of prompt differences for a case."""
    requests = case.get("requests", [])
    by_id = {r.get("id"): r for r in requests}

    summaries = []

    # Twin A vs Twin B
    a = by_id.get(case.get("case_id", "") + "-A")
    b = by_id.get(case.get("case_id", "") + "-B")
    if a and b:
        identical = prompts_identical(a.get("prompt", ""), b.get("prompt", ""))
        summaries.append({
            "comparison": "Twin A vs Twin B",
            "prompts_identical": identical,
            "diff": word_diff(a.get("prompt", ""), b.get("prompt", "")),
        })

    # Original vs repeat
    repeat = by_id.get(case.get("case_id", "") + "-repeat_A")
    if a and repeat:
        identical = prompts_identical(a.get("prompt", ""), repeat.get("prompt", ""))
        summaries.append({
            "comparison": "Original A vs Repeat A",
            "prompts_identical": identical,
            "diff": word_diff(a.get("prompt", ""), repeat.get("prompt", "")),
        })

    # Original vs masked
    masked_a = by_id.get(case.get("case_id", "") + "-masked_A")
    if a and masked_a:
        identical = prompts_identical(a.get("prompt", ""), masked_a.get("prompt", ""))
        summaries.append({
            "comparison": "Original A vs Masked A",
            "prompts_identical": identical,
            "diff": word_diff(a.get("prompt", ""), masked_a.get("prompt", "")),
        })

    # Output field diffs
    output_diffs = []
    if a and b:
        output_diffs.append({
            "comparison": "Output A vs B",
            "diffs": field_diff(a, b),
        })

    return {
        "case_id": case.get("case_id"),
        "prompt_comparisons": summaries,
        "output_comparisons": output_diffs,
    }
