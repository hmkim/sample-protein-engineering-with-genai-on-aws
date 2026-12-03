#!/usr/bin/env python3
"""Run and wait for the default-path Boltz-2 HealthOmics tool.

This script calls the same handler packaged into the AgentCore Gateway Lambda.
It is intended for release validation, not as a participant lab step.
"""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "lab5-agent" / "tools"
sys.path.insert(0, str(TOOLS))


def load_handler():
    path = TOOLS / "predict_complex" / "handler.py"
    spec = importlib.util.spec_from_file_location("predict_complex_handler", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate-id", action="append", dest="candidate_ids")
    parser.add_argument("--poll-seconds", type=int, default=60)
    parser.add_argument("--timeout-seconds", type=int, default=7200)
    parser.add_argument("--output", default="/tmp/healthomics-run.json")
    args = parser.parse_args()

    required = ["BUCKET", "OMICS_ROLE_ARN", "AWS_REGION"]
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise SystemExit(f"missing environment variables: {', '.join(missing)}")

    handler = load_handler()
    event = {"design_ids": args.candidate_ids} if args.candidate_ids else {}
    started = handler.predict_complex_start(event)
    print(json.dumps(started, default=str))
    if "error" in started:
        raise SystemExit(started["error"])

    deadline = time.time() + args.timeout_seconds
    final = None
    while time.time() < deadline:
        final = handler.predict_complex_status({"run_id": started["run_id"]})
        print(json.dumps(final, default=str), flush=True)
        status = final.get("status")
        if status == "COMPLETED":
            break
        if status in {"FAILED", "CANCELLED", "STOPPED"}:
            raise SystemExit(f"HealthOmics run ended in {status}: {final}")
        time.sleep(args.poll_seconds)
    else:
        raise TimeoutError(f"HealthOmics run {started['run_id']} did not finish in time")

    result = {"start": started, "final": final}
    Path(args.output).write_text(json.dumps(result, indent=2, default=str) + "\n")
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
