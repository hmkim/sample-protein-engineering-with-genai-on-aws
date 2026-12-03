#!/usr/bin/env python3
"""Generate the ProGen2 CPU deployment and inference notebooks."""

import argparse
import json
import os

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text}


def code(text):
    return {
        "cell_type": "code",
        "metadata": {},
        "execution_count": None,
        "outputs": [],
        "source": text,
    }


def notebook(cells):
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {
                "display_name": "Base (Python 3.12.9)",
                "language": "python",
                "name": "python3",
            },
            "language_info": {"name": "python", "version": "3.12.9"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


SETUP_DEPLOY = '''import os
import time

import boto3
import botocore

from utils.iam_helper import IamHelper

sts = boto3.client("sts")
account_id = sts.get_caller_identity()["Account"]
region = boto3.Session().region_name
S3_BUCKET = f"workshop-data-{account_id}"
PROGEN_PREFIX = "lab1-progen"
TARGET_PREFIX = "lab1-binder-design/target"
ECR_IMAGE_URI = f"{account_id}.dkr.ecr.{region}.amazonaws.com/models/progen2:progen2-small-43237a0"

iam_helper = IamHelper()
batch_service_role_arn = iam_helper.find_role_arn_by_pattern("BatchServiceRole")
batch_job_role_arn = iam_helper.find_role_arn_by_pattern("BatchJobRole")
instance_profile_arn = f"arn:aws:iam::{account_id}:instance-profile/EcsInstanceProfile"

print(f"Account ID: {account_id}")
print(f"Region: {region}")
print(f"S3 bucket: {S3_BUCKET}")
print(f"ECR image: {ECR_IMAGE_URI}")
'''

BUCKET_CODE = '''s3 = boto3.client("s3")
try:
    s3.head_bucket(Bucket=S3_BUCKET)
    print(f"Bucket already exists: {S3_BUCKET}")
except botocore.exceptions.ClientError:
    if region == "us-east-1":
        s3.create_bucket(Bucket=S3_BUCKET)
    else:
        s3.create_bucket(
            Bucket=S3_BUCKET,
            CreateBucketConfiguration={"LocationConstraint": region},
        )
    print(f"Created bucket: {S3_BUCKET}")
'''

TARGET_CODE = '''from Bio.PDB import PDBIO, PDBParser, Select
import urllib.request

TARGET_PDB_ID = "5O45"
os.makedirs("lab1-progen/input", exist_ok=True)
raw_pdb = f"lab1-progen/input/{TARGET_PDB_ID}.pdb"
target_pdb = "lab1-progen/input/target.pdb"
urllib.request.urlretrieve(f"https://files.rcsb.org/download/{TARGET_PDB_ID}.pdb", raw_pdb)


class ChainAOnly(Select):
    def accept_chain(self, chain):
        return chain.id == "A"


structure = PDBParser(QUIET=True).get_structure(TARGET_PDB_ID, raw_pdb)
writer = PDBIO()
writer.set_structure(structure)
writer.save(target_pdb, ChainAOnly())
target_key = f"{TARGET_PREFIX}/target.pdb"
s3.upload_file(target_pdb, S3_BUCKET, target_key)
print(f"Uploaded target to s3://{S3_BUCKET}/{target_key}")
'''

VPC_CODE = '''ec2 = boto3.client("ec2")
vpcs = ec2.describe_vpcs(Filters=[{"Name": "isDefault", "Values": ["true"]}])
if not vpcs["Vpcs"]:
    raise RuntimeError("No default VPC found. Create one or configure a VPC in this notebook.")
vpc_id = vpcs["Vpcs"][0]["VpcId"]
subnets = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])
subnet_ids = [item["SubnetId"] for item in subnets["Subnets"]]
if not subnet_ids:
    raise RuntimeError(f"No subnets found in {vpc_id}")
security_groups = ec2.describe_security_groups(
    Filters=[
        {"Name": "vpc-id", "Values": [vpc_id]},
        {"Name": "group-name", "Values": ["default"]},
    ]
)
security_group_id = security_groups["SecurityGroups"][0]["GroupId"]
print(f"Default VPC: {vpc_id}")
print(f"Subnets: {len(subnet_ids)}")
'''

COMPUTE_CODE = '''batch = boto3.client("batch")
compute_env_name = "progen2-cpu-compute-env"
try:
    response = batch.create_compute_environment(
        computeEnvironmentName=compute_env_name,
        type="MANAGED",
        state="ENABLED",
        computeResources={
            "type": "EC2",
            "minvCpus": 0,
            "maxvCpus": 32,
            "desiredvCpus": 0,
            "instanceTypes": ["c6i.xlarge", "c6a.xlarge", "c7i.xlarge"],
            "subnets": subnet_ids,
            "securityGroupIds": [security_group_id],
            "instanceRole": instance_profile_arn,
            "tags": {"Name": "ProGen2CpuCompute", "Purpose": "ProteinSequenceGeneration"},
        },
        serviceRole=batch_service_role_arn,
    )
    print(f"Created {response['computeEnvironmentName']}")
except batch.exceptions.ClientException as exc:
    if "already exists" not in str(exc):
        raise
    print(f"Compute environment already exists: {compute_env_name}")

print("Waiting for the compute environment to become VALID...")
while True:
    environments = batch.describe_compute_environments(
        computeEnvironments=[compute_env_name]
    )["computeEnvironments"]
    status = environments[0]["status"] if environments else "MISSING"
    print(f"  {status}")
    if status == "VALID":
        break
    if status in {"INVALID", "DELETED", "MISSING"}:
        raise RuntimeError(f"Compute environment status: {status}")
    time.sleep(15)
'''

QUEUE_CODE = '''job_queue_name = "progen2-cpu-queue"
try:
    response = batch.create_job_queue(
        jobQueueName=job_queue_name,
        state="ENABLED",
        priority=1,
        computeEnvironmentOrder=[{"order": 1, "computeEnvironment": compute_env_name}],
    )
    print(f"Created {response['jobQueueName']}")
except batch.exceptions.ClientException as exc:
    if "already exists" not in str(exc):
        raise
    print(f"Job queue already exists: {job_queue_name}")

while True:
    queues = batch.describe_job_queues(jobQueues=[job_queue_name])["jobQueues"]
    state = queues[0]["state"] if queues else "MISSING"
    print(f"Job queue state: {state}")
    if state == "ENABLED":
        break
    if state in {"DISABLED", "MISSING"}:
        raise RuntimeError(f"Job queue state: {state}")
    time.sleep(15)
'''

JOB_DEF_CODE = '''job_definition_name = "progen2-cpu-def"
response = batch.register_job_definition(
    jobDefinitionName=job_definition_name,
    type="container",
    containerProperties={
        "image": ECR_IMAGE_URI,
        "resourceRequirements": [
            {"type": "VCPU", "value": "2"},
            {"type": "MEMORY", "value": "6144"},
        ],
        "command": [
            "Ref::hfModelId",
            "Ref::s3InputParamsPath",
            "Ref::batchId",
            "Ref::batchSize",
            "Ref::batchNumber",
            "Ref::s3OutputPath",
        ],
        "environment": [{"name": "AWS_DEFAULT_REGION", "value": region}],
        "jobRoleArn": batch_job_role_arn,
    },
    retryStrategy={"attempts": 2},
    timeout={"attemptDurationSeconds": 3600},
)
print(f"Registered {response['jobDefinitionArn']}")
'''

ECR_CODE = '''repository = "models/progen2"
ecr = boto3.client("ecr")
try:
    images = ecr.describe_images(
        repositoryName=repository,
        imageIds=[{"imageTag": "progen2-small-43237a0"}],
    )["imageDetails"]
except ecr.exceptions.RepositoryNotFoundException as exc:
    raise RuntimeError(
        "Build and push lab1-progen/container before running this notebook."
    ) from exc
except ecr.exceptions.ImageNotFoundException as exc:
    raise RuntimeError(
        "The pinned models/progen2:progen2-small-43237a0 image is missing. Run the container build script."
    ) from exc

size_mb = images[0].get("imageSizeInBytes", 0) / (1024 * 1024)
print(f"ECR image is ready: {ECR_IMAGE_URI} ({size_mb:.1f} MB compressed)")
'''

DEPLOY_CELLS = [
    md("# Lab 1 default path: Deploy ProGen2 on AWS Batch CPU\n\n"
       "Create a CPU-based AWS Batch compute environment, queue, and job definition "
       "for ProGen2 protein sequence generation. This path runs in "
       "Workshop-Studio-provided accounts because it uses standard CPU instances."),
    md("::alert[ProGen2 generates protein sequences from a sequence prefix. It is not "
       "conditioned on the target structure or hotspot residues, so its outputs are "
       "not de novo binders against the target. The GPU self-paced path uses "
       "RFdiffusion and ProteinMPNN for target-conditioned design.]{header=\"Scientific scope\" type=\"warning\"}"),
    md("## Step 1: Read the AWS environment\n\n"
       "Resolve the account, Region, workshop bucket, container image, and IAM roles."),
    code(SETUP_DEPLOY),
    md("## Step 2: Check the workshop bucket\n\n"
       "Reuse the bucket created by the workshop stack. CustomerProvided runs create "
       "the bucket when it is absent."),
    code(BUCKET_CODE),
    md("## Step 3: Prepare the common target\n\n"
       "ProGen2 does not use the target during generation. Labs 3 and 4 still need a "
       "target structure to test candidate-target interaction hypotheses, so upload "
       "the same public example target used by the GPU path."),
    code("%pip install -q biopython"),
    code(TARGET_CODE),
    md("## Step 4: Find the default VPC\n\n"
       "AWS Batch launches CPU instances in the default VPC and its subnets."),
    code(VPC_CODE),
    md("## Step 5: Create the CPU compute environment\n\n"
       "The environment scales standard C-family instances from zero when jobs arrive. "
       "No EC2 GPU quota is required."),
    code(COMPUTE_CODE),
    md("## Step 6: Create the job queue\n\n"
       "The queue connects submitted jobs to the CPU compute environment."),
    code(QUEUE_CODE),
    md("## Step 7: Register the job definition\n\n"
       "The job definition requests two vCPUs and 6 GiB of memory. Its placeholders "
       "are filled by the inference notebook."),
    code(JOB_DEF_CODE),
    md("## Step 8: Check the ECR image\n\n"
       "Confirm that the ProGen2 CPU image exists before submitting jobs."),
    code(ECR_CODE),
    md("The CPU Batch resources are ready. Continue with `lab1-progen-inference.ipynb`."),
]

SETUP_INFER = '''import datetime
import json
import math
import os
import time

import boto3

sts = boto3.client("sts")
account_id = sts.get_caller_identity()["Account"]
region = boto3.Session().region_name
S3_BUCKET = f"workshop-data-{account_id}"
PROGEN_PREFIX = "lab1-progen"
MODEL_ID = "hugohrban/progen2-small"
JOB_QUEUE = "progen2-cpu-queue"
JOB_DEFINITION = "progen2-cpu-def"

batch = boto3.client("batch")
s3 = boto3.client("s3")
print(f"Account ID: {account_id}")
print(f"Region: {region}")
print(f"S3 bucket: {S3_BUCKET}")
'''

PARAMS_CODE = '''from Bio import SeqIO

# Set this to True only when the event facilitator directs you to use the
# checked-in, provenance-recorded fallback sequences instead of live Batch jobs.
USE_PRECOMPUTED = False

reference = next(SeqIO.parse("data/reference.fasta", "fasta"))
seed_prefix = str(reference.seq)[:14]
NUM_CANDIDATES = 10
BATCH_SIZE = 2
MAX_LENGTH = 100
TEMPERATURES = [0.2, 0.4, 0.6, 0.8]

configurations = []
for index in range(NUM_CANDIDATES):
    configurations.append({
        "prompt_id": f"candidate-{index + 1:03d}",
        "prompt": seed_prefix,
        "max_length": MAX_LENGTH,
        "temperature": TEMPERATURES[index % len(TEMPERATURES)],
        "top_p": 0.9,
        "top_k": 50,
        "seed": 1000 + index,
    })

run_id = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
run_prefix = f"{PROGEN_PREFIX}/designs/{run_id}"
params_key = f"{run_prefix}/inference-params.json"
local_params = "data/lab1-progen/inference-params.json"
os.makedirs(os.path.dirname(local_params), exist_ok=True)
with open(local_params, "w", encoding="utf-8") as stream:
    json.dump({"inference-params": configurations}, stream, indent=2)
s3.upload_file(local_params, S3_BUCKET, params_key)

print(f"Reference: {reference.id}")
print(f"Seed prefix: {seed_prefix}")
print(f"Candidates: {NUM_CANDIDATES}")
print(f"Run prefix: s3://{S3_BUCKET}/{run_prefix}")
'''

SUBMIT_CODE = '''jobs = []
if not USE_PRECOMPUTED:
    job_count = math.ceil(NUM_CANDIDATES / BATCH_SIZE)
    for batch_number in range(job_count):
        batch_id = f"batch-{batch_number:03d}"
        response = batch.submit_job(
            jobName=f"progen2-{batch_id}-{run_id}",
            jobQueue=JOB_QUEUE,
            jobDefinition=JOB_DEFINITION,
            parameters={
                "hfModelId": MODEL_ID,
                "s3InputParamsPath": f"s3://{S3_BUCKET}/{params_key}",
                "batchId": batch_id,
                "batchSize": str(BATCH_SIZE),
                "batchNumber": str(batch_number),
                "s3OutputPath": f"s3://{S3_BUCKET}/{run_prefix}",
            },
        )
        jobs.append(response)
        print(f"Submitted {response['jobName']} -> {response['jobId']}")
else:
    print("Skipping Batch submission and using the precomputed fallback")
job_ids = [job["jobId"] for job in jobs]
'''

WAIT_CODE = '''if not USE_PRECOMPUTED:
    terminal = {"SUCCEEDED", "FAILED"}
    while True:
        described = batch.describe_jobs(jobs=job_ids)["jobs"]
        states = {job["jobId"]: job["status"] for job in described}
        print(states)
        if len(states) == len(job_ids) and all(state in terminal for state in states.values()):
            break
        time.sleep(60)

    failed = [job for job in described if job["status"] == "FAILED"]
    if failed:
        reasons = [f"{job['jobName']}: {job.get('statusReason', 'unknown')}" for job in failed]
        raise RuntimeError("Batch generation failed: " + "; ".join(reasons))
    print("All ProGen2 jobs succeeded")
else:
    print("No Batch jobs to wait for")
'''

DOWNLOAD_CODE = '''local_run = f"data/lab1-progen/designs/{run_id}"
os.makedirs(local_run, exist_ok=True)
response = s3.list_objects_v2(Bucket=S3_BUCKET, Prefix=run_prefix + "/")
for item in response.get("Contents", []):
    key = item["Key"]
    if key.endswith(".fasta"):
        destination = os.path.join(local_run, os.path.basename(key))
        s3.download_file(S3_BUCKET, key, destination)

records = []
for name in sorted(os.listdir(local_run)):
    if name.endswith(".fasta"):
        records.extend(SeqIO.parse(os.path.join(local_run, name), "fasta"))
print(f"Downloaded {len(records)} candidates")
for record in records:
    print(record.id, len(record.seq), str(record.seq)[:24] + "...")
if len(records) != NUM_CANDIDATES:
    raise RuntimeError(f"Expected {NUM_CANDIDATES} candidates, found {len(records)}")
'''

FALLBACK_CODE = '''if USE_PRECOMPUTED:
    run_id = "precomputed"
    run_prefix = f"{PROGEN_PREFIX}/designs/{run_id}"
    for name in os.listdir("data/precomputed/lab1-progen"):
        if name.endswith(".fasta"):
            s3.upload_file(
                f"data/precomputed/lab1-progen/{name}",
                S3_BUCKET,
                f"{run_prefix}/{name}",
            )
    print(f"Uploaded the precomputed candidates to s3://{S3_BUCKET}/{run_prefix}")
'''

INFER_CELLS = [
    md("# Lab 1 default path: Generate protein candidates with ProGen2\n\n"
       "Generate ten protein sequences from a reference prefix across parallel "
       "AWS Batch CPU jobs, then store the FASTA files in Amazon S3."),
    md("::alert[The generated sequences are not target-conditioned binder designs. "
       "Labs 2 to 4 use them to demonstrate screening, complex prediction, and "
       "interface-score interpretation. A high model score is not evidence of "
       "binding.]{header=\"Interpretation\" type=\"warning\"}"),
    md("## Step 1: Read the environment\n\n"
       "Use the CPU Batch resources created in the deployment notebook."),
    code("%pip install -q biopython"),
    code(SETUP_INFER),
    md("## Step 2: Build the generation configurations\n\n"
       "Use the first 14 residues of the provided reference as a sequence prefix. "
       "Vary temperature and random seed to create a small candidate library. "
       "The prefix guides sequence continuation but does not encode the target."),
    code(PARAMS_CODE),
    md("## Optional event fallback\n\n"
       "When a live Batch run cannot finish during an event, set "
       "`USE_PRECOMPUTED = True` in the previous cell. The notebook uploads "
       "the pinned-model fallback data and skips job submission."),
    code(FALLBACK_CODE),
    md("## Step 3: Submit parallel CPU jobs\n\n"
       "Each job generates two candidates. AWS Batch scales the CPU compute "
       "environment from zero and writes one FASTA file per job."),
    code(SUBMIT_CODE),
    md("## Step 4: Wait for completion\n\n"
       "Poll until every job succeeds or fails. The first run includes EC2 launch "
       "and the pull of the pinned container image."),
    code(WAIT_CODE),
    md("## Step 5: Download and verify the sequences\n\n"
       "Download the generated FASTA files and check the candidate count."),
    code(DOWNLOAD_CODE),
    md("## Hand off to Lab 2\n\n"
       "Set `DESIGN_SOURCE = \"progen2\"` in the Lab 2 inference notebook. It "
       "loads the newest run under `lab1-progen/designs/`."),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default=REPO_ROOT)
    args = parser.parse_args()
    os.makedirs(args.output_dir, exist_ok=True)
    outputs = {
        "lab1-progen-deployment.ipynb": notebook(DEPLOY_CELLS),
        "lab1-progen-inference.ipynb": notebook(INFER_CELLS),
    }
    for name, data in outputs.items():
        path = os.path.join(args.output_dir, name)
        with open(path, "w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=1)
            stream.write("\n")
        print(f"Wrote {path}")


if __name__ == "__main__":
    main()
