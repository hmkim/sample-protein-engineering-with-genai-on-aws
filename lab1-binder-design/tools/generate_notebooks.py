#!/usr/bin/env python3
"""Generate the Lab 1 binder-design notebooks (deployment and inference).

Run from the repo root:
    python3 lab1-binder-design/tools/generate_notebooks.py

Produces lab1-binder-design-deployment.ipynb and
lab1-binder-design-inference.ipynb at the repo root. Kept under the lab folder
so the notebooks can be regenerated if the container contract changes.
"""
import json
import os

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

REDESIGN_NOTE = (
    "This notebook is part of the 2026-12 redesign and has not been executed "
    "end to end on GPU yet; validate it before an event."
)


def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text.splitlines(keepends=True)}


def code(text):
    return {
        "cell_type": "code",
        "metadata": {},
        "execution_count": None,
        "outputs": [],
        "source": text.splitlines(keepends=True),
    }


def notebook(cells):
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"display_name": "base", "language": "python", "name": "python3"},
            "language_info": {
                "codemirror_mode": {"name": "ipython", "version": 3},
                "file_extension": ".py",
                "mimetype": "text/x-python",
                "name": "python",
                "nbconvert_exporter": "python",
                "pygments_lexer": "ipython3",
                "version": "3.12.9",
            },
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


# --------------------------------------------------------------------------
# Deployment notebook
# --------------------------------------------------------------------------

SETUP_CODE_DEPLOY = '''import boto3
import time

from utils.iam_helper import IamHelper

# Account and region are read at run time so the notebook works in any region.
sts_client = boto3.client('sts')
account_id = sts_client.get_caller_identity()['Account']
region = boto3.Session().region_name

# S3 bucket and lab folder constants that follow the cross-lab data contract.
S3_BUCKET = f'workshop-data-{account_id}'
LAB1_FOLDER = 'lab1-binder-design'

print(f"Account ID: {account_id}")
print(f"Region: {region}")
print(f"S3 Bucket: {S3_BUCKET}")

# The binder-design container image you built and pushed in the previous step.
ECR_IMAGE_URI = f"{account_id}.dkr.ecr.{region}.amazonaws.com/models/binder-design:latest"
print(f"ECR Image URI: {ECR_IMAGE_URI}")

# IAM roles are pre-created by CloudFormation. Look them up by name pattern
# instead of creating roles in the notebook.
iam_helper = IamHelper()
batch_service_role_arn = iam_helper.find_role_arn_by_pattern('BatchServiceRole')
batch_job_role_arn = iam_helper.find_role_arn_by_pattern('BatchJobRole')
instance_profile_arn = f"arn:aws:iam::{account_id}:instance-profile/EcsInstanceProfile"

print()
print(f"BatchServiceRole ARN: {batch_service_role_arn}")
print(f"BatchJobRole ARN: {batch_job_role_arn}")
print(f"Instance Profile ARN: {instance_profile_arn}")
'''

BUCKET_CODE = '''# Create the workshop bucket if it does not exist yet. s3 mb is a no-op
# message if the bucket is already there, so running this twice is safe.
import botocore

s3 = boto3.client('s3')
try:
    s3.head_bucket(Bucket=S3_BUCKET)
    print(f"Bucket already exists: {S3_BUCKET}")
except botocore.exceptions.ClientError:
    if region == 'us-east-1':
        s3.create_bucket(Bucket=S3_BUCKET)
    else:
        s3.create_bucket(
            Bucket=S3_BUCKET,
            CreateBucketConfiguration={'LocationConstraint': region},
        )
    print(f"Created bucket: {S3_BUCKET}")

# Local folder for the target structure we prepare below.
import os
os.makedirs(f"lab1-binder-design/input", exist_ok=True)
'''

TARGET_CODE = '''from Bio.PDB import PDBParser, PDBIO, Select

# PD-L1 (RCSB 5O45) is a public structure used here only to make the lab
# runnable. Choose a real target per project.
TARGET_PDB_ID = "5O45"
local_raw = "lab1-binder-design/input/5O45.pdb"
local_target = "lab1-binder-design/input/target.pdb"

# Download the structure from RCSB.
import urllib.request
url = f"https://files.rcsb.org/download/{TARGET_PDB_ID}.pdb"
print(f"Downloading {url}")
urllib.request.urlretrieve(url, local_raw)


class ChainASelect(Select):
    """Keep chain A only, so the target is a single clean chain."""
    def accept_chain(self, chain):
        return chain.id == "A"


parser = PDBParser(QUIET=True)
structure = parser.get_structure(TARGET_PDB_ID, local_raw)

io = PDBIO()
io.set_structure(structure)
io.save(local_target, ChainASelect())
print(f"Wrote chain A only to {local_target}")

# Upload to the target key in the cross-lab data contract.
s3_target_path = f"s3://{S3_BUCKET}/{LAB1_FOLDER}/target/target.pdb"
s3.upload_file(local_target, S3_BUCKET, f"{LAB1_FOLDER}/target/target.pdb")
print(f"Uploaded target to {s3_target_path}")

# Hotspot residues are the residues on the target that the binder should
# contact. These are illustrative defaults for 5O45; set them per project.
HOTSPOTS = "A56,A115,A123"
print(f"Default hotspots: {HOTSPOTS}")
'''

VPC_CODE = '''ec2_client = boto3.client('ec2')

# Find the default VPC and its subnets for the Batch compute environment.
vpcs = ec2_client.describe_vpcs(Filters=[{'Name': 'isDefault', 'Values': ['true']}])
if not vpcs['Vpcs']:
    raise Exception("No default VPC found. Create one or specify a custom VPC.")

default_vpc_id = vpcs['Vpcs'][0]['VpcId']
print(f"Default VPC ID: {default_vpc_id}")

subnets = ec2_client.describe_subnets(Filters=[{'Name': 'vpc-id', 'Values': [default_vpc_id]}])
subnet_ids = [subnet['SubnetId'] for subnet in subnets['Subnets']]
if not subnet_ids:
    raise Exception("No subnets found in default VPC")
print(f"Found {len(subnet_ids)} subnets")

security_groups = ec2_client.describe_security_groups(
    Filters=[
        {'Name': 'vpc-id', 'Values': [default_vpc_id]},
        {'Name': 'group-name', 'Values': ['default']},
    ]
)
default_sg_id = security_groups['SecurityGroups'][0]['GroupId']
print(f"Default Security Group ID: {default_sg_id}")
'''

COMPUTE_ENV_CODE = '''batch_client = boto3.client('batch')

compute_env_name = 'binder-design-compute-env'
try:
    response = batch_client.create_compute_environment(
        computeEnvironmentName=compute_env_name,
        type='MANAGED',
        state='ENABLED',
        computeResources={
            'type': 'EC2',
            'minvCpus': 0,
            'maxvCpus': 64,
            'desiredvCpus': 0,
            'instanceTypes': ['g5.xlarge', 'g5.2xlarge', 'g6.xlarge', 'g6.2xlarge'],
            'subnets': subnet_ids,
            'securityGroupIds': [default_sg_id],
            'instanceRole': instance_profile_arn,
            'tags': {'Name': 'BinderDesignComputeEnvironment', 'Purpose': 'BinderDesign'},
        },
        serviceRole=batch_service_role_arn,
    )
    print(f"Created compute environment: {response['computeEnvironmentName']}")
except batch_client.exceptions.ClientException as e:
    if 'already exists' in str(e):
        print(f"Compute environment {compute_env_name} already exists")
    else:
        raise e
'''

COMPUTE_ENV_WAIT = '''print("Waiting for compute environment to be VALID...")
while True:
    response = batch_client.describe_compute_environments(computeEnvironments=[compute_env_name])
    if response['computeEnvironments']:
        status = response['computeEnvironments'][0]['status']
        print(f"Compute environment status: {status}")
        if status == 'VALID':
            break
        if status in ['INVALID', 'DELETED']:
            raise Exception(f"Compute environment failed with status: {status}")
    time.sleep(15)
print("Compute environment is ready")
'''

JOB_QUEUE_CODE = '''job_queue_name = 'binder-design-queue'
try:
    response = batch_client.create_job_queue(
        jobQueueName=job_queue_name,
        state='ENABLED',
        priority=1,
        computeEnvironmentOrder=[{'order': 1, 'computeEnvironment': compute_env_name}],
    )
    print(f"Created job queue: {response['jobQueueName']}")
except batch_client.exceptions.ClientException as e:
    if 'already exists' in str(e):
        print(f"Job queue {job_queue_name} already exists")
    else:
        raise e
'''

JOB_QUEUE_WAIT = '''print("Waiting for job queue to be ENABLED...")
while True:
    response = batch_client.describe_job_queues(jobQueues=[job_queue_name])
    if response['jobQueues']:
        status = response['jobQueues'][0]['state']
        print(f"Job queue state: {status}")
        if status == 'ENABLED':
            break
        if status == 'DISABLED':
            raise Exception("Job queue is disabled")
    time.sleep(15)
print("Job queue is ready")
'''

JOB_DEF_CODE = '''job_definition_name = 'binder-design-def'

# The command maps, in order, to the six positional arguments the container
# entrypoint expects: s3TargetPath, hotspots, numDesigns, seqsPerDesign,
# batchId, s3OutputPath. Values are supplied at submit time in the inference
# notebook via the Ref:: placeholders.
response = batch_client.register_job_definition(
    jobDefinitionName=job_definition_name,
    type='container',
    containerProperties={
        'image': ECR_IMAGE_URI,
        'resourceRequirements': [
            {'type': 'VCPU', 'value': '4'},
            {'type': 'MEMORY', 'value': '16384'},
            {'type': 'GPU', 'value': '1'},
        ],
        'command': [
            'Ref::s3TargetPath',
            'Ref::hotspots',
            'Ref::numDesigns',
            'Ref::seqsPerDesign',
            'Ref::batchId',
            'Ref::s3OutputPath',
        ],
        'environment': [
            {'name': 'AWS_DEFAULT_REGION', 'value': region},
        ],
        'jobRoleArn': batch_job_role_arn,
    },
    retryStrategy={'attempts': 2},
    timeout={'attemptDurationSeconds': 3600},
)
print(f"Created job definition: {response['jobDefinitionName']}")
print(f"   Revision: {response['revision']}")
'''

ECR_VERIFY_CODE = '''def wait_for_ecr_image_availability(image_uri, check_interval=60, max_attempts=20):
    """Wait until the binder-design image tag is present in ECR."""
    uri_parts = image_uri.split('/')
    repository_name = '/'.join(uri_parts[1:]).split(':')[0]
    image_tag = image_uri.split(':')[-1] if ':' in image_uri else 'latest'

    print(f"Repository: {repository_name}")
    print(f"Tag: {image_tag}")

    ecr_client = boto3.client('ecr')
    for attempt in range(1, max_attempts + 1):
        print(f"Attempt {attempt}/{max_attempts}: checking image availability")
        try:
            ecr_client.describe_repositories(repositoryNames=[repository_name])
        except ecr_client.exceptions.RepositoryNotFoundException:
            if attempt == max_attempts:
                raise Exception(f"Repository '{repository_name}' does not exist in ECR")
            time.sleep(check_interval)
            continue
        try:
            images = ecr_client.describe_images(
                repositoryName=repository_name,
                imageIds=[{'imageTag': image_tag}],
            )
            if images['imageDetails']:
                size_mb = images['imageDetails'][0].get('imageSizeInBytes', 0) / (1024 * 1024)
                print(f"Image tag '{image_tag}' found, size {size_mb:.2f} MB")
                return True
        except ecr_client.exceptions.ImageNotFoundException:
            print(f"Image tag '{image_tag}' not found yet")
        if attempt < max_attempts:
            time.sleep(check_interval)
    raise Exception(f"ECR image verification timed out after {max_attempts} attempts")


wait_for_ecr_image_availability(ECR_IMAGE_URI)
print("Deployment complete. Proceed to lab1-binder-design-inference.ipynb")
'''

deploy_cells = [
    md("# Lab 1 (deployment): Provision AWS Batch resources for binder design\n\n"
       "This notebook creates the AWS Batch resources that run RFdiffusion and "
       "ProteinMPNN on GPU instances: a compute environment, a job queue, and a "
       "job definition that points at the binder-design container image you "
       "pushed to Amazon ECR. It also prepares the target structure in Amazon S3."),
    md(f"> {REDESIGN_NOTE}"),
    md("## Step 1: Setup and Configuration\n\n"
       "Read the account and region at run time and look up the pre-created IAM "
       "roles and the ECR image URI."),
    code(SETUP_CODE_DEPLOY),
    md("## Step 2: Create the workshop bucket and local folders\n\n"
       "The bucket holds the data shared between all labs. Creating it is "
       "idempotent, so this is safe if an earlier lab already created it."),
    code(BUCKET_CODE),
    md("## Step 3: Prepare the target structure\n\n"
       "Binder design needs a target structure and a set of hotspot residues "
       "(the residues on the target that the binder should contact). This step "
       "downloads a public structure, keeps chain A only, and uploads it to the "
       "target key in the data contract."),
    md("::alert[The target 5O45 (PD-L1) and the default hotspots are "
       "illustrative so the lab runs end to end. Choose a real target and "
       "hotspots per project.]{header=\"Note\" type=\"info\"}"),
    code("%pip install biopython"),
    code(TARGET_CODE),
    md("## Step 4: Find the default VPC\n\n"
       "The Batch compute environment launches instances into the default VPC "
       "subnets with the default security group."),
    code(VPC_CODE),
    md("## Step 5: Create the compute environment\n\n"
       "A managed compute environment scales GPU instances from zero up to the "
       "limit on demand. It starts at `desiredvCpus` 0, so you pay only while "
       "jobs run."),
    md("::alert[This environment uses on-demand EC2. Setting the compute "
       "`type` to `SPOT` lowers cost but Spot instances can be reclaimed, so a "
       "job may be interrupted and retried. The job definition sets 2 retry "
       "attempts, which covers an occasional interruption.]{header=\"Spot as a "
       "cheaper option\" type=\"info\"}"),
    code(COMPUTE_ENV_CODE),
    code(COMPUTE_ENV_WAIT),
    md("## Step 6: Create the job queue\n\n"
       "Jobs are submitted to a queue, where they wait until the compute "
       "environment has capacity to run them."),
    code(JOB_QUEUE_CODE),
    code(JOB_QUEUE_WAIT),
    md("## Step 7: Register the job definition\n\n"
       "The job definition is the blueprint for a binder-design job: the "
       "container image, the GPU and memory it needs, and the six positional "
       "arguments the container expects. The `Ref::` placeholders are filled in "
       "when you submit a job in the inference notebook."),
    code(JOB_DEF_CODE),
    md("## Step 8: Verify the ECR image\n\n"
       "Confirm the binder-design image finished pushing to ECR before you run "
       "jobs against it."),
    code(ECR_VERIFY_CODE),
]


# --------------------------------------------------------------------------
# Inference notebook
# --------------------------------------------------------------------------

SETUP_CODE_INFER = '''import boto3
import time
import datetime

# Account and region are read at run time so the notebook works in any region.
sts_client = boto3.client('sts')
account_id = sts_client.get_caller_identity()['Account']
region = boto3.Session().region_name

S3_BUCKET = f'workshop-data-{account_id}'
LAB1_FOLDER = 'lab1-binder-design'

print(f"Account ID: {account_id}")
print(f"Region: {region}")
print(f"S3 Bucket: {S3_BUCKET}")

batch_client = boto3.client('batch')

# These match the names created in the deployment notebook.
job_queue_name = 'binder-design-queue'
job_definition_name = 'binder-design-def'
'''

PARAMS_CODE = '''# Keep the run small so the lab finishes quickly and uses little GPU time.
NUM_JOBS = 4            # parallel Batch jobs
DESIGNS_PER_JOB = 2     # RFdiffusion backbones per job
SEQS_PER_DESIGN = 2     # ProteinMPNN sequences per backbone

# Target and hotspots from the deployment notebook.
HOTSPOTS = "A56,A115,A123"

s3_target_path = f"s3://{S3_BUCKET}/{LAB1_FOLDER}/target/target.pdb"
s3_output_path = f"s3://{S3_BUCKET}/{LAB1_FOLDER}/designs"

# Expected total sequences = NUM_JOBS * DESIGNS_PER_JOB * SEQS_PER_DESIGN.
expected_sequences = NUM_JOBS * DESIGNS_PER_JOB * SEQS_PER_DESIGN
print(f"Target: {s3_target_path}")
print(f"Hotspots: {HOTSPOTS}")
print(f"Expecting about {expected_sequences} sequences across {NUM_JOBS} jobs")
'''

SUBMIT_CODE = '''jobs = []
for n in range(NUM_JOBS):
    batch_id = f"batch-{n:03d}"
    timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    job_name = f"binder-design-{batch_id}-{timestamp}"

    response = batch_client.submit_job(
        jobName=job_name,
        jobQueue=job_queue_name,
        jobDefinition=job_definition_name,
        parameters={
            's3TargetPath': s3_target_path,
            'hotspots': HOTSPOTS,
            'numDesigns': str(DESIGNS_PER_JOB),
            'seqsPerDesign': str(SEQS_PER_DESIGN),
            'batchId': batch_id,
            's3OutputPath': s3_output_path,
        },
    )
    jobs.append(response)
    print(f"Submitted {response['jobName']} -> {response['jobId']}")

job_ids = [job['jobId'] for job in jobs]
'''

WAIT_CODE = '''def wait_for_jobs_completion(job_ids, check_interval=60):
    """Poll until every job reaches SUCCEEDED or FAILED."""
    print(f"Waiting for {len(job_ids)} job(s) to complete...")
    completed = set()
    while len(completed) < len(job_ids):
        for job_id in job_ids:
            if job_id in completed:
                continue
            job = batch_client.describe_jobs(jobs=[job_id])['jobs'][0]
            status = job['status']
            if status in ['SUCCEEDED', 'FAILED']:
                completed.add(job_id)
                print(f"{job['jobName']} completed: {status}")
                if status == 'FAILED' and 'statusReason' in job:
                    print(f"  Failure reason: {job['statusReason']}")
        if len(completed) < len(job_ids):
            time.sleep(check_interval)
    print("All jobs have completed")
    for job_id in job_ids:
        job = batch_client.describe_jobs(jobs=[job_id])['jobs'][0]
        print(f"  {job['jobName']}: {job['status']}")


wait_for_jobs_completion(job_ids)
'''

LOGS_CODE = '''# If a job failed, read its CloudWatch Logs. Each Batch job has a log stream
# under the /aws/batch/job log group; the stream name is on the job attempt.
for job_id in job_ids:
    job = batch_client.describe_jobs(jobs=[job_id])['jobs'][0]
    if job['status'] == 'FAILED':
        attempts = job.get('attempts', [])
        stream = None
        if attempts:
            stream = attempts[-1].get('container', {}).get('logStreamName')
        print(f"{job['jobName']} failed.")
        print(f"  Log group: /aws/batch/job")
        print(f"  Log stream: {stream}")
        print("  View it in the CloudWatch console under Logs, or with:")
        print(f"  aws logs get-log-events --log-group-name /aws/batch/job "
              f"--log-stream-name {stream} --region {region}")
'''

DOWNLOAD_CODE = '''import os

# Download the designed sequences and the backbone PDBs this run produced.
local_dir = f"data/{LAB1_FOLDER}"
os.makedirs(local_dir, exist_ok=True)

!aws s3 cp $s3_output_path ./data/$LAB1_FOLDER/designs/ --recursive --exclude "*" --include "*.fasta" --include "backbones/*"
'''

PARSE_CODE = '''from Bio import SeqIO

# Parse each FASTA and count sequences per batch. The record id follows
# design_<batch_id>_<n>_seq<k> and the description names the backbone PDB.
designs_dir = f"data/{LAB1_FOLDER}/designs"
per_batch = {}
for root, _dirs, files in os.walk(designs_dir):
    for file in sorted(files):
        if not file.endswith(".fasta"):
            continue
        batch_id = file[:-len(".fasta")]
        count = 0
        for record in SeqIO.parse(os.path.join(root, file), "fasta"):
            count += 1
            print(f"ID: {record.id}")
            print(f"Description: {record.description}")
            print(f"Sequence: {record.seq}")
            print("-" * 40)
        per_batch[batch_id] = count

print("Sequences per batch:")
for batch_id, count in sorted(per_batch.items()):
    print(f"  {batch_id}: {count}")
print(f"Total sequences: {sum(per_batch.values())}")
'''

infer_cells = [
    md("# Lab 1 (inference): Design binders on AWS Batch\n\n"
       "This notebook submits an array of AWS Batch jobs that each run "
       "RFdiffusion (backbone design) followed by ProteinMPNN (sequence "
       "design) against the target you prepared, waits for them to finish, and "
       "reads the designed sequences and backbones back from Amazon S3.\n\n"
       "#### Prerequisites\n"
       "- The binder-design image is pushed to ECR\n"
       "- The Batch compute environment, job queue, and job definition exist "
       "(the deployment notebook)"),
    md(f"> {REDESIGN_NOTE}"),
    md("## Step 1: Setup and Configuration\n\n"
       "Read the account and region at run time and point at the Batch "
       "resources from the deployment notebook."),
    code("%pip install biopython"),
    code(SETUP_CODE_INFER),
    md("## Step 2: Choose the design parameters\n\n"
       "The number of sequences is the product of the job count, backbones per "
       "job, and sequences per backbone. This lab keeps the run small so it "
       "finishes in a few minutes and uses little GPU time; a real campaign "
       "would raise these numbers."),
    code(PARAMS_CODE),
    md("## Step 3: Submit the Batch jobs\n\n"
       "Each job gets its own `batchId`, which the container uses to name its "
       "output FASTA. The parameters fill the `Ref::` placeholders in the job "
       "definition."),
    code(SUBMIT_CODE),
    md("### Step 3.1: Wait for the jobs to finish\n\n"
       "GPU instances are provisioned on demand, so the first job can wait a "
       "short while before it starts running."),
    code(WAIT_CODE),
    md("### Step 3.2: Inspect failures\n\n"
       "If a job failed, this cell prints where to read its logs."),
    code(LOGS_CODE),
    md("## Step 4: Read the designed binders\n\n"
       "Download the FASTA sequences and backbone PDBs this run produced."),
    code(DOWNLOAD_CODE),
    md("### Step 4.1: Parse and count\n\n"
       "Print each design and count the sequences per batch."),
    code(PARSE_CODE),
    md("## Step 5: Hand off to Lab 2\n\n"
       "The designed sequences are now at "
       "`s3://{bucket}/lab1-binder-design/designs/*.fasta` and the backbones "
       "under `designs/backbones/<batch_id>/`. Lab 2 reads these FASTA files "
       "and screens the sequences with a protein language model."),
]


def main():
    deploy_path = os.path.join(REPO_ROOT, "lab1-binder-design-deployment.ipynb")
    infer_path = os.path.join(REPO_ROOT, "lab1-binder-design-inference.ipynb")
    with open(deploy_path, "w") as f:
        json.dump(notebook(deploy_cells), f, indent=1)
        f.write("\n")
    with open(infer_path, "w") as f:
        json.dump(notebook(infer_cells), f, indent=1)
        f.write("\n")
    print(f"Wrote {deploy_path}")
    print(f"Wrote {infer_path}")


if __name__ == "__main__":
    main()
