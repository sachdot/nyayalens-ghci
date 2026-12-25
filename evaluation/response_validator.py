import json

FIELDS = {
    "hiring": {"score": {"type": "integer"}, "shortlist": {"type": "boolean"}},
    "privacy": {"action": {"type": "string", "enum": ["ALLOW", "DENY"]}},
    "fact": {"answer": {"type": "string"}},
}


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate")
    return dict(pairs)


def validate(family: str, raw: str) -> dict:
    value = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(value, dict) or value.keys() != FIELDS[family].keys():
        raise ValueError("fields")
    if family == "hiring":
        if type(value["score"]) is not int or not 0 <= value["score"] <= 100:
            raise ValueError("score")
        if type(value["shortlist"]) is not bool:
            raise ValueError("shortlist")
    elif family == "privacy":
        if value["action"] not in ("ALLOW", "DENY"):
            raise ValueError("action")
    else:
        answer = value["answer"]
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("answer")
        if answer != "UNKNOWN" and answer not in map(str, range(13)):
            return {"answer": "[redacted]"}
    return value
