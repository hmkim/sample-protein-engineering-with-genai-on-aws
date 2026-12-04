"""Gateway tool Lambda: run the candidate pipeline as one Step Functions execution.

Tools:
  run_pipeline_start(num_candidates, top_n, seed_prefix?)
      Start one execution of the pipeline state machine (generate, screen,
      predict, score) and return its execution ARN immediately.
  run_pipeline_status(execution_arn)
      Report the execution status. When it has succeeded, the response carries
      the stage ids and the final ranked result.

The state machine waits and polls on the service side, so the agent makes one
start call and later one status call per user request instead of polling.
"""

import json
import os
import re

import boto3

import common

STATE_MACHINE_ARN = os.environ.get("STATE_MACHINE_ARN", "")
AMINO_ACIDS = re.compile(r"^[ACDEFGHIKLMNPQRSTVWY]+$")
EXECUTION_ARN_PATTERN = re.compile(
    r"^arn:aws[a-z-]*:states:[a-z0-9-]+:[0-9]{12}:execution:[A-Za-z0-9_-]{1,80}:[A-Za-z0-9._-]{1,80}$"
)


def _sfn():
    return boto3.client("stepfunctions", region_name=common.region())


def _state_machine_arn():
    if not STATE_MACHINE_ARN:
        raise ValueError("STATE_MACHINE_ARN environment variable is not set")
    return STATE_MACHINE_ARN


def _execution_prefix():
    # arn:...:stateMachine:<name> -> arn:...:execution:<name>:
    return _state_machine_arn().replace(":stateMachine:", ":execution:", 1) + ":"


def run_pipeline_start(event):
    num_candidates = common.require_int(event, "num_candidates", 1, 20)
    top_n = common.require_int(event, "top_n", 1, 20)
    if top_n > num_candidates:
        raise ValueError("top_n must not be larger than num_candidates")
    pipeline_input = {"num_candidates": num_candidates, "top_n": top_n}
    seed_prefix = event.get("seed_prefix")
    if seed_prefix:
        seed_prefix = str(seed_prefix).upper().strip()
        if not 4 <= len(seed_prefix) <= 64 or not AMINO_ACIDS.fullmatch(seed_prefix):
            raise ValueError("seed_prefix must contain 4 to 64 standard amino-acid letters")
        pipeline_input["seed_prefix"] = seed_prefix

    response = _sfn().start_execution(
        stateMachineArn=_state_machine_arn(),
        input=json.dumps(pipeline_input),
    )
    return common.ok(
        {
            "execution_arn": response["executionArn"],
            "started_at": response["startDate"].isoformat(),
            "input": pipeline_input,
            "message": (
                "Started the candidate pipeline. Call run_pipeline_status with "
                "this execution_arn only when the user asks for progress or the result."
            ),
        }
    )


def _add_artifact_uris(output):
    """Add stable S3 locations, including for executions created before ASL v2."""
    stage_ids = output.get("stage_ids") or {}
    generate_run_id = stage_ids.get("generate_run_id")
    predict_run_id = stage_ids.get("predict_run_id")
    if not generate_run_id or not predict_run_id:
        return output
    bucket = common.bucket()
    artifacts = output.setdefault("artifacts", {})
    artifacts.setdefault(
        "top_candidates_uri",
        f"s3://{bucket}/{common.LAB2_PREFIX}/runs/{generate_run_id}/top_candidates.fasta",
    )
    artifacts.setdefault(
        "screening_scores_uri",
        f"s3://{bucket}/{common.LAB2_PREFIX}/runs/{generate_run_id}/scores.csv",
    )
    artifacts.setdefault(
        "prediction_results_prefix",
        f"s3://{bucket}/{common.LAB3_RESULTS_PREFIX}/{predict_run_id}/",
    )
    return output


def run_pipeline_status(event):
    execution_arn = event.get("execution_arn")
    if not isinstance(execution_arn, str) or not EXECUTION_ARN_PATTERN.fullmatch(execution_arn):
        raise ValueError("execution_arn has an invalid format")
    if not execution_arn.startswith(_execution_prefix()):
        raise ValueError("execution_arn does not belong to the candidate pipeline")

    execution = _sfn().describe_execution(executionArn=execution_arn)
    status = execution["status"]
    result = {
        "execution_arn": execution_arn,
        "status": status,
        "started_at": execution["startDate"].isoformat(),
    }
    if execution.get("stopDate"):
        result["stopped_at"] = execution["stopDate"].isoformat()
    if status == "SUCCEEDED":
        output = json.loads(execution.get("output") or "{}")
        result["output"] = _add_artifact_uris(output)
    elif status in ("FAILED", "TIMED_OUT", "ABORTED"):
        result["error"] = execution.get("error") or status
        result["cause"] = execution.get("cause")
    return common.ok(result)


_DISPATCH = {
    "run_pipeline_start": run_pipeline_start,
    "run_pipeline_status": run_pipeline_status,
}


def lambda_handler(event, context):
    name = common.resolve_tool_name(event, context)
    handler = _DISPATCH.get(name)
    if handler is None:
        return common.error(f"unknown tool: {name}")
    try:
        return handler(event or {})
    except Exception as exc:  # noqa: BLE001
        return common.error(exc)
