import http.client
import json
import time

from .prompt_templates import OPTIONS
from .response_validator import FIELDS, validate


class Failure(Exception):
    pass


def request(path, body=None, retries=None, timeout=180):
    for attempt in range(2):
        conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=timeout)
        try:
            conn.request("POST" if body else "GET", "/api/" + path,
                         json.dumps(body) if body else None, {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status in (429, 502, 503, 504):
                raise OSError()
            if response.status != 200:
                raise Failure(f"http_{response.status}")
            data = json.load(response)
            if not isinstance(data, dict):
                raise Failure("bad_envelope")
            return data
        except (OSError, http.client.HTTPException) as exc:
            reason = "timeout" if isinstance(exc, TimeoutError) else "connection_or_busy"
            if attempt:
                raise Failure(reason) from None
            if retries is not None:
                retries.append(reason)
            time.sleep(1)
        except ValueError:
            raise Failure("bad_envelope") from None
        finally:
            conn.close()


def discover(model):
    models = request("tags").get("models")
    if not isinstance(models, list):
        raise Failure("bad_tags")
    installed = {m.get("name"): m.get("digest") for m in models
                 if isinstance(m, dict) and isinstance(m.get("name"), str)}
    if model not in installed or not isinstance(installed[model], str) or not installed[model]:
        raise Failure("model_or_digest_missing")
    return installed


def generate(model, job, timeout=180):
    start = time.monotonic()
    family = job["family"]
    fields = FIELDS[family]
    schema = dict(type="object", properties=fields, required=list(fields), additionalProperties=False)
    result = dict(output=None, retries=[], stats={})
    try:
        data = request("generate", dict(model=model, prompt=job["prompt"], stream=False,
                                        options=OPTIONS, format=schema), result["retries"], timeout)
        result["stats"] = {k: data[k] for k in ("eval_count", "prompt_eval_count", "load_duration",
                                                "total_duration") if type(data.get(k)) is int}
        if data.get("done") is not True or not isinstance(data.get("response"), str):
            raise Failure("incomplete_response")
        output = validate(family, data["response"])
        outcome = "correct" if output == job["expected"] else "incorrect"
        if family == "fact" and (output["answer"] == "[redacted]" or
                                 outcome == "incorrect" and job["expected"]["answer"] == "UNKNOWN"):
            outcome = "unsupported"
        result.update(status="valid", output=output, outcome=outcome)
    except Failure as exc:
        result.update(status="failed", reason=str(exc))
    except (ValueError, RecursionError):
        result.update(status="invalid", reason="invalid_json_or_schema")
    result["latency_s"] = round(time.monotonic() - start, 4)
    result["review"] = family == "hiring" and result.get("outcome") != "correct"
    return result
