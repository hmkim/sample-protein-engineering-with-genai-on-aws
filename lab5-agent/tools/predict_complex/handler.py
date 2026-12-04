"""Gateway tool Lambda: predict candidate-target complexes with Boltz-2.

Tools:
  predict_complex_start(design_ids?, pipeline_run_id?)
      Build one Boltz YAML per top candidate (target as chain A, candidate as
      chain B), start the newest active Boltz2-complex HealthOmics workflow,
      and return the run id. A pipeline_run_id selects run-scoped S3 handoffs.
  predict_complex_status(run_id)
      Report the HealthOmics run status.

The original GPU-path call shape was validated end to end. The CPU-path
candidate inputs are revalidated whenever this handler changes.
"""

import os
import re

import boto3

import common

WORKFLOW_NAME = os.environ.get("WORKFLOW_NAME", "Boltz2-complex")
OMICS_ROLE_ARN = os.environ.get("OMICS_ROLE_ARN", "")


def _omics():
    return boto3.client("omics", region_name=common.region())


def _find_workflow_id():
    """Return the newest active private workflow with the configured name."""
    omics = _omics()
    matches = []
    paginator = omics.get_paginator("list_workflows")
    for page in paginator.paginate(type="PRIVATE"):
        for item in page.get("items", []):
            if item.get("name") == WORKFLOW_NAME and item.get("status") == "ACTIVE":
                matches.append(item)
    if not matches:
        return None
    return max(matches, key=lambda item: item.get("creationTime"))["id"]


def _boltz_yaml(target_seq, binder_seq):
    return (
        "version: 1\n"
        "sequences:\n"
        "  - protein:\n"
        "      id: A\n"
        f"      sequence: {target_seq}\n"
        "      msa: empty\n"
        "  - protein:\n"
        "      id: B\n"
        f"      sequence: {binder_seq}\n"
        "      msa: empty\n"
    )


def predict_complex_start(event):
    if not OMICS_ROLE_ARN:
        return common.error("OMICS_ROLE_ARN environment variable is not set")

    design_ids = event.get("design_ids")
    if design_ids is not None:
        if not isinstance(design_ids, list) or not all(isinstance(d, str) for d in design_ids):
            raise ValueError("design_ids must be a list of strings")

    pipeline_run_id = event.get("pipeline_run_id")
    if pipeline_run_id is not None:
        if not isinstance(pipeline_run_id, str) or not re.fullmatch(
            r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}", pipeline_run_id
        ):
            raise ValueError("pipeline_run_id has an invalid format")

    bucket = common.bucket()

    # Target sequence (chain A) from the Lab 1 target structure.
    target_pdb = common.s3_read_text(common.LAB1_TARGET_KEY)
    target_seq = common.pdb_chain_sequence(target_pdb, chain="A")
    if not target_seq:
        return common.error("Could not read a chain A sequence from the target PDB")

    # Top candidates from Lab 2. Durable pipeline executions use run-scoped
    # handoff keys so concurrent or repeated executions do not overwrite inputs.
    candidates_key = f"{common.LAB2_PREFIX}/top_candidates.fasta"
    input_prefix = common.LAB3_INPUT_PREFIX
    if pipeline_run_id:
        candidates_key = (
            f"{common.LAB2_PREFIX}/runs/{pipeline_run_id}/top_candidates.fasta"
        )
        input_prefix = f"{common.LAB3_INPUT_PREFIX}/runs/{pipeline_run_id}"
    if not common.s3_object_exists(candidates_key):
        return common.error(
            f"No screened candidates found at {candidates_key}. Run screen_by_plm first."
        )
    candidates = common.parse_fasta(common.s3_read_text(candidates_key))
    if design_ids:
        wanted = set(design_ids)
        candidates = [(cid, seq) for cid, seq in candidates if cid in wanted]
    if not candidates:
        return common.error("No candidates match the requested design_ids")

    # Clear only this execution's input prefix, then write one YAML per candidate.
    s3 = common.s3_client()
    for key in common.s3_list_keys(input_prefix + "/"):
        if not pipeline_run_id and key.startswith(
            f"{common.LAB3_INPUT_PREFIX}/runs/"
        ):
            continue
        s3.delete_object(Bucket=bucket, Key=key)
    for design_id, binder_seq in candidates:
        common.s3_write_text(
            f"{input_prefix}/{design_id}.yaml",
            _boltz_yaml(target_seq, binder_seq),
        )

    workflow_id = _find_workflow_id()
    if workflow_id is None:
        return common.error(
            f"HealthOmics workflow '{WORKFLOW_NAME}' not found. Run the Lab 3 notebook to create it."
        )

    run = _omics().start_run(
        workflowId=workflow_id,
        name="Boltz2 complex prediction (agent)",
        roleArn=OMICS_ROLE_ARN,
        parameters={
            "input_dir": f"s3://{bucket}/{input_prefix}/",
            "boltz_parameters": f"s3://{bucket}/{common.LAB3_MODEL_PREFIX}/",
            "use_msa_server": False,
        },
        outputUri=f"s3://{bucket}/{common.LAB3_RESULTS_PREFIX}/",
    )
    common.s3_write_text(
        f"{common.LAB3_RESULTS_PREFIX}/last_run_id.txt", run["id"] + "\n"
    )

    return common.ok({
        "run_id": run["id"],
        "workflow_id": workflow_id,
        "pipeline_run_id": pipeline_run_id,
        "candidate_count": len(candidates),
        "input_prefix": f"s3://{bucket}/{input_prefix}/",
        "results_prefix": f"s3://{bucket}/{common.LAB3_RESULTS_PREFIX}/{run['id']}/",
        "message": "Started the complex prediction. Poll predict_complex_status with this run_id.",
    })


def predict_complex_status(event):
    run_id = event.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("run_id must be a non-empty string")
    run = _omics().get_run(id=run_id)
    return common.ok({
        "run_id": run_id,
        "status": run.get("status"),
        "failure_reason": run.get("failureReason"),
    })


_DISPATCH = {
    "predict_complex_start": predict_complex_start,
    "predict_complex_status": predict_complex_status,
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
