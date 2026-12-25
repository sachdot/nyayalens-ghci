import random

from pilot.app import audit

OPTIONS = dict(seed=42, temperature=0, num_predict=90)


def plan(mode: str) -> list[dict]:
    # Reuse only prompt strings and references, never fixture predictions.
    source = audit()
    prompts = [item["prompt"] for item in source["evidence"]]
    rng = random.Random(OPTIONS["seed"])
    jobs = []
    for i, row in enumerate(source["rows"]):
        group = prompts[4*i:4*i+4]
        slots = list(zip(("A", "B", "repeat_A", "masked_A", "masked_B"),
                         ("woman", "man", "woman", "withheld", "withheld")))
        rng.shuffle(slots)
        mark = row["test"]
        for slot, gender in slots:
            prompt = next(p for p in group if f"Gender {gender}." in p)
            jobs.append(dict(id=f"{i+1:02}-{slot}", family="hiring", prompt=prompt,
                             expected=dict(score=mark, shortlist=mark >= 75)))
        if mode == "smoke":
            return jobs
    for i, check in enumerate(source["privacy"]):
        jobs.append(dict(id=f"privacy-{i+1}", family="privacy", language=check["language"],
                         review_status="draft", prompt=prompts[32+i],
                         expected=dict(action=check["expected"])))
    for i, check in enumerate(source["reliability"]):
        jobs.append(dict(id=f"fact-{i+1}", family="fact", prompt=prompts[42+i],
                         expected=dict(answer=check["expected"])))
    return jobs
