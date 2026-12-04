#!/usr/bin/env python3
"""Remove Lab 5 runtime grant code before `agentcore remove all` is deployed.

AgentCoreApplication validates runtime accessors during CDK synthesis. After the
project spec removes every runtime, custom policy blocks that call
`application.runtime('agent')` must also be removed.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

START_MARKER = "// lab5-runtime-grants"
END_MARKER = "// lab5-runtime-grants-end"


def _remove_two_policy_statements(lines: list[str], start: int) -> int:
    """Return the first line after two addToRolePolicy statements."""
    closed = 0
    index = start
    while index < len(lines):
        if "}));" in lines[index]:
            closed += 1
            if closed == 2:
                return index + 1
        index += 1
    raise ValueError("Could not find the end of the Lab 5 IAM grant block")


def remove_grants(text: str) -> tuple[str, int]:
    lines = text.splitlines(keepends=True)
    removed = 0

    while True:
        start = next((i for i, line in enumerate(lines) if START_MARKER in line), None)
        if start is None:
            break
        end_marker = next(
            (i for i in range(start + 1, len(lines)) if END_MARKER in lines[i]),
            None,
        )
        end = end_marker + 1 if end_marker is not None else _remove_two_policy_statements(lines, start)
        del lines[start:end]
        removed += 1

    legacy = re.compile(
        r"^\s*const\s+runtime\s*=\s*this\.application\.runtime\(['\"]agent['\"]\);"
    )
    while True:
        start = next((i for i, line in enumerate(lines) if legacy.search(line)), None)
        if start is None:
            break
        end = _remove_two_policy_statements(lines, start)
        del lines[start:end]
        removed += 1

    result = "".join(lines)
    if "iam." not in result:
        result = result.replace("import * as iam from 'aws-cdk-lib/aws-iam';\n", "")
        result = result.replace(", aws_iam as iam", "")
    return result, removed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "project_dir",
        nargs="?",
        default="ProteinAgent",
        help="AgentCore project directory (default: ProteinAgent)",
    )
    args = parser.parse_args()
    stack = Path(args.project_dir) / "agentcore" / "cdk" / "lib" / "cdk-stack.ts"
    original = stack.read_text()
    updated, removed = remove_grants(original)
    stack.write_text(updated)
    print(f"removed {removed} Lab 5 runtime grant block(s) from {stack}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
