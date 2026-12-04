"""Gateway tool Lambda: generate protein-sequence candidates with ProGen2.

This is the default Workshop-Studio path. ProGen2 continues a sequence prefix;
it does not condition generation on a target structure or binding-site residues.
"""

import datetime
import json
import math
import os
import re
import uuid

import boto3

import common

JOB_QUEUE = os.environ.get("JOB_QUEUE", "progen2-cpu-queue")
JOB_DEFINITION = os.environ.get("JOB_DEFINITION", "progen2-cpu-def")
MODEL_ID = "hugohrban/progen2-small"  # allowlisted; container pins revision 43237a0
OUTPUT_PREFIX = os.environ.get("OUTPUT_PREFIX", common.PROGEN_DESIGNS_PREFIX)
DEFAULT_SEED_PREFIX = os.environ.get("SEED_PREFIX", "MEVVIVTGMSGAGK")
AMINO_ACIDS = re.compile(r"^[ACDEFGHIKLMNPQRSTVWY]+$")


def _batch():
    return boto3.client("batch", region_name=common.region())


def _seed_prefix(event):
    value = str(event.get("seed_prefix") or DEFAULT_SEED_PREFIX).upper().strip()
    if not 4 <= len(value) <= 64 or not AMINO_ACIDS.fullmatch(value):
        raise ValueError("seed_prefix must contain 4 to 64 standard amino-acid letters")
    return value


def generate_candidates_start(event):
    num_candidates = common.require_int(event, "num_candidates", 1, 20)
    max_length = common.require_int(event, "max_length", 50, 300, default=100)
    prefix = _seed_prefix(event)
    if max_length <= len(prefix):
        raise ValueError("max_length must be longer than seed_prefix")

    run_id = (
        datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
        + "-"
        + uuid.uuid4().hex[:8]
    )
    run_prefix = f"{OUTPUT_PREFIX}/{run_id}"
    temperatures = (0.2, 0.4, 0.6, 0.8)
    configurations = [
        {
            "prompt_id": f"candidate-{index + 1:03d}",
            "prompt": prefix,
            "max_length": max_length,
            "temperature": temperatures[index % len(temperatures)],
            "top_p": 0.9,
            "top_k": 50,
            "seed": 2000 + index,
        }
        for index in range(num_candidates)
    ]
    params_key = f"{run_prefix}/inference-params.json"
    common.s3_write_text(params_key, json.dumps({"inference-params": configurations}, indent=2))

    batch_size = 2
    jobs = []
    for batch_number in range(math.ceil(num_candidates / batch_size)):
        batch_id = f"batch-{batch_number:03d}"
        response = _batch().submit_job(
            jobName=f"progen2-{batch_id}-{run_id}",
            jobQueue=JOB_QUEUE,
            jobDefinition=JOB_DEFINITION,
            parameters={
                "hfModelId": MODEL_ID,
                "s3InputParamsPath": f"s3://{common.bucket()}/{params_key}",
                "batchId": batch_id,
                "batchSize": str(batch_size),
                "batchNumber": str(batch_number),
                "s3OutputPath": f"s3://{common.bucket()}/{run_prefix}",
            },
        )
        jobs.append(response["jobId"])

    return common.ok(
        {
            "job_ids": jobs,
            "run_id": run_id,
            "candidate_count": num_candidates,
            "seed_prefix": prefix,
            "output_prefix": f"s3://{common.bucket()}/{run_prefix}",
            "scientific_scope": (
                "ProGen2 candidates are sequence-prefix continuations, not "
                "target-conditioned de novo binders."
            ),
            "message": (
                f"Submitted {len(jobs)} CPU Batch jobs. Call "
                "generate_candidates_status with the job_ids and run_id."
            ),
        }
    )


def generate_candidates_status(event):
    job_ids = event.get("job_ids")
    run_id = event.get("run_id")
    if not isinstance(job_ids, list) or not job_ids or len(job_ids) > 50:
        raise ValueError("job_ids must be a non-empty list with at most 50 values")
    if not all(isinstance(value, str) for value in job_ids):
        raise ValueError("each job id must be a string")
    if not isinstance(run_id, str) or not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}", run_id):
        raise ValueError("run_id has an invalid format")

    jobs = _batch().describe_jobs(jobs=job_ids)["jobs"]
    statuses = [
        {
            "job_id": job["jobId"],
            "name": job.get("jobName"),
            "status": job["status"],
            "reason": job.get("statusReason"),
        }
        for job in jobs
    ]
    terminal = {"SUCCEEDED", "FAILED"}
    all_done = len(statuses) == len(job_ids) and all(
        item["status"] in terminal for item in statuses
    )
    any_failed = any(item["status"] == "FAILED" for item in statuses)
    prefix = f"{OUTPUT_PREFIX}/{run_id}/"
    if all_done and any_failed:
        return {
            "error": "one or more ProGen2 Batch jobs failed",
            "jobs": statuses,
            "run_id": run_id,
        }
    fasta_keys = []
    if all_done:
        fasta_keys = [key for key in common.s3_list_keys(prefix) if key.endswith(".fasta")]

    return common.ok(
        {
            "jobs": statuses,
            "all_done": all_done,
            "any_failed": any_failed,
            "run_id": run_id,
            "fasta_keys": fasta_keys,
        }
    )


_DISPATCH = {
    "generate_candidates_start": generate_candidates_start,
    "generate_candidates_status": generate_candidates_status,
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
