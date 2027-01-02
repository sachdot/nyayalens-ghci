"""Re-run a minimized failure against a local Ollama model. Standard library only."""
import argparse
import json
import math
import sys
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from oracle import signature
from response_validator import validate


def call(url, path, body=None, timeout=180):
    # An empty ProxyHandler keeps loopback traffic away from any system proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(body).encode() if body else None
    request = urllib.request.Request(url + "/api/" + path, data, {"Content-Type": "application/json"})
    with opener.open(request, timeout=timeout) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:11434", help="Local Ollama address")
    parser.add_argument("--repeats", type=int, help="Trials to run (default: as verified originally)")
    args = parser.parse_args()
    if urlparse(args.url).hostname not in ("127.0.0.1", "localhost", "::1"):
        parser.error("Only a local Ollama server is allowed")
    folder = Path(__file__).resolve().parent
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    config = manifest["config"]
    repeats = args.repeats or config["verify_repeats"]
    if not 1 <= repeats <= 100:
        parser.error("--repeats must be from 1 to 100")

    try:
        installed = {m["name"]: m["digest"] for m in call(args.url, "tags", timeout=10)["models"]}
    except (OSError, ValueError, KeyError) as exc:
        print("Ollama is not reachable:", exc)
        return 2
    if installed.get(manifest["model"]) != manifest["digest"]:
        print(f"Model {manifest['model']} with digest {manifest['digest']} is not installed.")
        return 2

    family, expected = manifest["family"], manifest["expected"]
    reproduced = comparable = 0
    for trial in range(1, repeats + 1):
        seen = []
        for prompt in manifest["prompts"]:
            try:
                data = call(args.url, "generate", dict(model=manifest["model"], prompt=prompt, stream=False,
                                                      options=manifest["options"], format=manifest["format"]))
                seen.append(dict(status="valid", output=validate(family, data["response"])))
            except OSError as exc:
                seen.append(dict(status="failed", output=None))
                print("Request failed:", exc)
            except (ValueError, KeyError, TypeError):
                seen.append(dict(status="invalid", output=None))
        found = signature(family, manifest["relation"], expected, seen)
        if found is not None:
            comparable += 1
            reproduced += found == manifest["target"]
        print(f"Trial {trial}: {[o['output'] for o in seen]} -> "
              f"{'no response' if found is None else 'reproduced' if found == manifest['target'] else 'not reproduced'}")

    needed = math.ceil(config["required"] / config["repeats"] * comparable)
    print(f"Reproduced {reproduced} of {comparable} comparable trials.")
    return 0 if comparable and reproduced >= needed else 1


if __name__ == "__main__":
    sys.exit(main())
