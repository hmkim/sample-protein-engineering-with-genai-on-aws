# Protein candidate and binder design at scale on AWS

Sample code for a Workshop Studio lab that runs in two account modes:

- **Workshop Studio default:** ProGen2 sequence generation on CPU AWS Batch.
  This path runs without EC2 GPU quota. The sequences are not target-conditioned
  binders; downstream models rank interaction hypotheses for follow-up.
- **CustomerProvided self-paced:** RFdiffusion and ProteinMPNN on GPU AWS Batch.
  This path performs structure-based, target-conditioned de novo binder design.

Both paths write results to Amazon S3 and then use the same downstream services.

| Lab | Service | Default Workshop Studio path | CustomerProvided GPU path |
| --- | --- | --- | --- |
| 1 | AWS Batch | Generate protein sequences with ProGen2 on CPU | Design target-conditioned backbones and sequences with RFdiffusion + ProteinMPNN |
| 2 | Amazon SageMaker AI | CPU endpoints; rank ProGen2 candidates with ESM-2 and treat masked SaProt output as diagnostic | CPU or GPU endpoints; use ESM-2 and structure-aware SaProt ranking when backbones exist |
| 3 | AWS HealthOmics | Predict candidate-target complexes with Boltz-2 | Same |
| 4 | Notebook | Rank predicted interfaces with ipSAE | Same |
| 5 | Amazon Bedrock AgentCore | Start and inspect a durable Step Functions workflow through two tools | Optional GPU design handler remains available for custom deployment |

Embedding distance, Boltz-2 confidence, ipTM, and ipSAE are model-derived
prioritization signals. They do not prove that a generated sequence binds the
target. Experimental validation is required.

## Layout

```text
lab1-progen-deployment.ipynb           Lab 1 default: CPU Batch resources
lab1-progen-inference.ipynb            Lab 1 default: ProGen2 generation
lab1-progen/                           ProGen2 container and notebook generator
lab1-binder-design-deployment.ipynb    Lab 1 advanced: GPU Batch resources
lab1-binder-design-inference.ipynb     Lab 1 advanced: RFdiffusion + ProteinMPNN
lab1-binder-design/                    GPU binder-design container and inputs
lab2-plm-screening-deployment.ipynb    Lab 2: deploy ESM-2 and SaProt endpoints
lab2-plm-screening-inference.ipynb     Lab 2: source-aware embedding and ranking
lab2-plm-screening/                    endpoint inference scripts
lab3-boltz-on-healthomics.ipynb        Lab 3: Boltz-2 private workflow and runs
lab3-complex-prediction/               container and Nextflow definition
lab4-ipsae-scoring.ipynb               Lab 4: ipSAE scoring and ranking
lab5-agentcore-agent.ipynb             Lab 5: gateway tools and agent deployment
lab5-agent/                            Lambda tools and Strands agent
utils/                                 shared helpers
```

## Prerequisites

The notebooks target Amazon SageMaker Studio Code Editor with the
`Base (Python 3.12.9)` kernel and Docker available. The execution role needs the
permissions created by the workshop CloudFormation templates, including access
to AWS Batch, Amazon ECR, AWS HealthOmics, the workshop S3 bucket, Lambda, and
Amazon Bedrock AgentCore.

The CustomerProvided path also needs EC2 G-family quota and SageMaker GPU
endpoint quota. Standard Workshop-Studio-provided accounts do not supply EC2 GPU
quota, so use the ProGen2 CPU path there.

## Run order

### Workshop Studio default

1. Build `lab1-progen/container`, then run `lab1-progen-deployment.ipynb` and
   `lab1-progen-inference.ipynb`.
2. Run the Lab 2 notebooks with `DESIGN_SOURCE=progen2` and CPU compute mode.
3. Run Labs 3 and 4. Build the Lab 3 image from a committed checkout; it is
   pushed under an immutable `boltz2-<git SHA>` tag.
4. Run `lab5-agentcore-agent.ipynb` and the terminal steps in
   `lab5-agent/README.md`. Lab 5 needs Node.js 22 or later and AgentCore CLI 1.6.0
   (`lab5-agent/setup.sh` checks Node.js and installs the pinned CLI). Keep the Lab 2 endpoints running
   until Lab 5 is finished.

### CustomerProvided self-paced

1. Build `lab1-binder-design/container`, then run the two binder-design notebooks.
2. Run Lab 2 with `DESIGN_SOURCE=binder_design`. Set
   `WORKSHOP_COMPUTE_MODE=gpu` only when the account has endpoint quota.
3. Continue with Labs 3 to 5.

## Validation status

The RFdiffusion, PLM, HealthOmics, and ipSAE implementation has been exercised
in live AWS accounts. The pinned ProGen2 image and CPU Batch path produced ten
candidate sequences from five jobs, and their checksummed fallback files are
under `data/precomputed/lab1-progen/`. The CPU SageMaker path deployed both 650M
models on `ml.m5.2xlarge` and returned 1,280-dimensional embeddings. A live
HealthOmics run completed five Boltz-2 GPU tasks, followed by run-scoped ipSAE
scoring.

The earlier AgentCore Gateway exposed eight low-level tools. A live Nova 2 Lite
runtime invoked them, but model-driven polling exceeded the agent loop's
recursion depth after 808 seconds. The current revision replaces that loop with
a Standard Step Functions workflow and gives the agent only
`run_pipeline_start` and `run_pipeline_status`. In a fresh live Workshop Studio
test, the rendered ASL passed service validation, four Batch jobs generated
eight candidates, screening selected three run-scoped handoffs, three
HealthOmics GPU tasks completed, and the Step Functions execution reached
`SUCCEEDED` in about 41 minutes. Stateless status checks returned once per
request, AgentCore Memory recalled the execution ARN across turns, and the final
response reported S3 artifact locations with the required non-binding caveat.
The Runtime, Memory, Gateway, state machine, Lambda tools, and SageMaker
endpoints were then removed through the documented cleanup path.

## Model and tool sources

| Model or tool | Upstream source | License |
| --- | --- | --- |
| ProGen2-small | https://huggingface.co/hugohrban/progen2-small and https://github.com/salesforce/progen | BSD-3-Clause |
| RFdiffusion | https://github.com/RosettaCommons/RFdiffusion | Upstream repository license |
| ProteinMPNN | https://github.com/dauparas/ProteinMPNN | MIT |
| ESM-2 | https://github.com/facebookresearch/esm | MIT |
| SaProt | https://github.com/westlake-repl/SaProt | MIT |
| Foldseek | https://github.com/steineggerlab/foldseek | GPL-3.0 |
| Boltz | https://github.com/jwohlwend/boltz | MIT |
| ipSAE | https://github.com/DunbrackLab/IPSAE (pinned to commit `6174cf9e71cb1bd660cc805856a18c4871a6dec3`) | MIT |

The generated and precomputed sequences in this repository are instructional
samples. They are not experimentally validated proteins or confirmed binders.

## License

MIT-0. See `LICENSE`. Models and external tools retain their upstream licenses.
