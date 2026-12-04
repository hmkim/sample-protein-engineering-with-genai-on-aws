"""Gateway tool Lambda: design binder backbones and sequences on AWS Batch.

Tools:
  design_binders_start(num_designs, seqs_per_design, hotspots?)
      Submit one Batch job per design and return the job ids and output prefix.
  design_binders_status(job_ids)
      Report each job's status and, when all have finished, the FASTA keys.

SCAFFOLD: validate the Batch argument contract and the Gateway event shape
before an event.
"""

import datetime
import os

import boto3

import common

JOB_QUEUE = os.environ.get("JOB_QUEUE", "binder-design-queue")
JOB_DEFINITION = os.environ.get("JOB_DEFINITION", "binder-design-def")


def _batch():
    return boto3.client("batch", region_name=common.region())


def design_binders_start(event):
    num_designs = common.require_int(event, "num_designs", 1, 20)
    seqs_per_design = common.require_int(event, "seqs_per_design", 1, 8)
    hotspots = common.clean_hotspots(event)

    bucket = common.bucket()
    s3_target = f"s3://{bucket}/{common.LAB1_TARGET_KEY}"
    s3_output = f"s3://{bucket}/{common.LAB1_DESIGNS_PREFIX}"

    batch = _batch()
    timestamp = datetime.datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    jobs = []
    for n in range(num_designs):
        batch_id = f"batch-{n:03d}"
        response = batch.submit_job(
            jobName=f"binder-design-{batch_id}-{timestamp}",
            jobQueue=JOB_QUEUE,
            jobDefinition=JOB_DEFINITION,
            parameters={
                "s3TargetPath": s3_target,
                "hotspots": hotspots,
                "numDesigns": "1",
                "seqsPerDesign": str(seqs_per_design),
                "batchId": batch_id,
                "s3OutputPath": s3_output,
            },
        )
        jobs.append({"job_id": response["jobId"], "batch_id": batch_id})

    return common.ok({
        "job_ids": [j["job_id"] for j in jobs],
        "batch_ids": [j["batch_id"] for j in jobs],
        "hotspots": hotspots,
        "seqs_per_design": seqs_per_design,
        "output_prefix": s3_output,
        "message": (
            f"Submitted {len(jobs)} binder-design jobs. "
            "Call design_binders_status with these job_ids to track them."
        ),
    })


def design_binders_status(event):
    job_ids = event.get("job_ids")
    if not isinstance(job_ids, list) or not job_ids:
        raise ValueError("job_ids must be a non-empty list of Batch job ids")
    if len(job_ids) > 50:
        raise ValueError("pass at most 50 job ids")
    if not all(isinstance(j, str) for j in job_ids):
        raise ValueError("each job id must be a string")

    batch = _batch()
    described = batch.describe_jobs(jobs=job_ids)["jobs"]
    statuses = []
    for job in described:
        statuses.append({
            "job_id": job["jobId"],
            "name": job.get("jobName"),
            "status": job["status"],
            "reason": job.get("statusReason"),
        })

    terminal = {"SUCCEEDED", "FAILED"}
    all_done = bool(statuses) and all(s["status"] in terminal for s in statuses)
    any_failed = any(s["status"] == "FAILED" for s in statuses)

    fasta_keys = []
    if all_done and not any_failed:
        fasta_keys = [
            key for key in common.s3_list_keys(common.LAB1_DESIGNS_PREFIX + "/")
            if key.endswith(".fasta")
        ]

    return common.ok({
        "jobs": statuses,
        "all_done": all_done,
        "any_failed": any_failed,
        "fasta_keys": fasta_keys,
    })


_DISPATCH = {
    "design_binders_start": design_binders_start,
    "design_binders_status": design_binders_status,
}


def lambda_handler(event, context):
    name = common.resolve_tool_name(event, context)
    handler = _DISPATCH.get(name)
    if handler is None:
        return common.error(f"unknown tool: {name}")
    try:
        return handler(event or {})
    except Exception as exc:  # noqa: BLE001 - return a readable error to the agent
        return common.error(exc)
