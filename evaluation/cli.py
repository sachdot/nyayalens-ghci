import argparse
import sys

from .ollama_client import Failure, discover
from .runner import run


def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group(required=True)
    for name in ("check", "smoke", "pilot"):
        modes.add_argument("--" + name, action="store_const", const=name, dest="mode")
    parser.add_argument("--model", default="qwen2.5:3b")
    args = parser.parse_args()
    if args.mode == "check":
        print("Python", sys.version.split()[0], "standard library loaded")
        try:
            print("Local models", discover(args.model))
        except Failure as exc:
            print(exc, "Check Ollama and installed models.")
            return 1
        return 0
    result = run(args.mode, args.model)
    return int(result["state"] != "complete" or result["invalid"] > 0)


if __name__ == "__main__":
    sys.exit(main())
