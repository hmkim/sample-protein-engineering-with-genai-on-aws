#!/usr/bin/env python3
"""Run the current Strands agent entrypoint without deploying a new runtime."""

import argparse
import asyncio
import importlib.util
import json
import os
from pathlib import Path


def load_agent():
    path = Path(__file__).resolve().parents[1] / "lab5-agent" / "agent" / "agent.py"
    spec = importlib.util.spec_from_file_location("protein_agent_entrypoint", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def run(prompt):
    module = load_agent()
    result = module.invoke({"prompt": prompt}, context=None)
    if hasattr(result, "__await__"):
        result = await result
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--prompt",
        default=(
            "List the available tools and explain which candidate-generation path "
            "is the default. Do not call any tool."
        ),
    )
    args = parser.parse_args()
    missing = [name for name in ("GATEWAY_URL", "MODEL_ID", "AWS_REGION") if not os.environ.get(name)]
    if missing:
        raise SystemExit(f"missing environment variables: {', '.join(missing)}")
    print(json.dumps(asyncio.run(run(args.prompt)), indent=2, default=str))


if __name__ == "__main__":
    main()
