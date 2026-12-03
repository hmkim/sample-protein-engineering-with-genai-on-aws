# Protein binder design at scale on AWS

Sample code for a hands-on workshop that designs protein binders against a
target and runs each stage of the pipeline on the AWS service that fits it.
Each lab writes its results to Amazon S3 and the next lab reads them.

| Lab | Service | What it does | Models and tools |
|---|---|---|---|
| 1 | AWS Batch | Design binder backbones and sequences as parallel GPU jobs | RFdiffusion, ProteinMPNN |
| 2 | Amazon SageMaker AI | Screen the designs with protein language models served as endpoints | ESM-2, SaProt |
| 3 | AWS HealthOmics | Predict the binder-target complex as a private GPU workflow | Boltz-2 (Nextflow) |
| 4 | Notebook | Score the binder-target interaction | ipSAE |
| 5 | Amazon Bedrock AgentCore | Run the whole pipeline from a plain-language request | Strands Agents, Amazon Bedrock |

All models are open source with permissive licenses (BSD, MIT). See each lab
folder's README for details and the per-lab notes on what has been validated.

## Layout

```
lab1-binder-design-deployment.ipynb   Lab 1: Batch compute environment, queue, job definition
lab1-binder-design-inference.ipynb    Lab 1: submit design jobs, collect FASTA + backbones
lab1-binder-design/                   container (RFdiffusion + ProteinMPNN) and input notes
lab2-plm-screening-deployment.ipynb   Lab 2: deploy ESM-2 and SaProt endpoints
lab2-plm-screening-inference.ipynb    Lab 2: embed, rank, keep top candidates
lab2-plm-screening/                   inference scripts for both endpoints
lab3-boltz-on-healthomics.ipynb       Lab 3: Boltz-2 private workflow and runs
lab3-complex-prediction/              container and Nextflow definition
lab4-ipsae-scoring.ipynb              Lab 4: ipSAE scoring and ranking
lab4-interaction-scoring/             notes
lab5-agentcore-agent.ipynb            Lab 5: gateway tools and agent deployment
lab5-agent/                           tool Lambdas, Strands agent, setup script
utils/                                shared helpers (IAM role lookup, PDB utilities)
```

## Prerequisites

The notebooks are written for Amazon SageMaker Studio Code Editor with the
`Base (Python 3.12.9)` kernel and Docker available. The SageMaker execution
role needs these managed policies plus read and write access to the workshop
S3 bucket (`workshop-data-<account-id>`):

```
arn:aws:iam::aws:policy/AWSBatchFullAccess
arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryFullAccess
arn:aws:iam::aws:policy/AmazonOmicsFullAccess
```

Lab 5 also needs the Lambda, AgentCore and CDK deployment permissions
described in `lab5-agent/README.md`, and the IAM roles the workshop's
CloudFormation templates create (`BatchServiceRole`, `BatchJobRole`,
`OmicsWorkflowRole`, `AgentToolsLambdaRole`, `AgentCoreGatewayRole`).

## Running the labs

Run the notebooks in order. Each lab depends on the S3 outputs of the one
before it:

1. `lab1-binder-design-deployment.ipynb`, then `lab1-binder-design-inference.ipynb`
2. `lab2-plm-screening-deployment.ipynb`, then `lab2-plm-screening-inference.ipynb`
3. `lab3-boltz-on-healthomics.ipynb`
4. `lab4-ipsae-scoring.ipynb`
5. `lab5-agentcore-agent.ipynb`, then the terminal steps in `lab5-agent/README.md`

## Validation status

This branch is a redesign in progress. The notebooks, containers and agent
code have been checked for syntax and for consistency of the S3 data contract
between labs, but they have not yet been executed end to end on GPU against a
live AWS account. Each lab README lists what remains to be validated before
running an event.

## License

MIT-0. See `LICENSE`.
