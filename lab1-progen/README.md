# Lab 1 default path: ProGen2 on AWS Batch CPU

This path runs in Workshop-Studio-provided accounts. ProGen2 generates protein
sequences from a short reference prefix on CPU instances managed by AWS Batch.
The results are written under `s3://workshop-data-<account-id>/lab1-progen/`.

ProGen2 is not conditioned on a target structure or binding-site residues. Its
outputs are protein-sequence candidates for workflow and interaction-hypothesis
experiments, not de novo binders against the workshop target. The separate
`lab1-binder-design/` path uses RFdiffusion and ProteinMPNN for target-conditioned
design and requires a CustomerProvided account with EC2 GPU quota.

## Model source and pinning

The image uses the BSD-3-Clause `hugohrban/progen2-small` mirror of the original
Salesforce ProGen2-small model described by Nijkamp et al.:

- Model card: https://huggingface.co/hugohrban/progen2-small
- Paper: https://arxiv.org/abs/2206.13517
- Pinned model revision: `43237a0b733c6629226a079266d2985c9fdce9b7`
- Pinned SageMaker PyTorch CPU base-image digest:
  `sha256:fe40bbbcd795555beb25f4b93323ddee3a0b43b96bfd9ab1e0e396846468e4f6`

ProGen2 needs custom Transformers code. The Docker build downloads the reviewed
revision into the image, and Batch runs with `HF_HUB_OFFLINE=1`. The entrypoint
rejects every model ID except `hugohrban/progen2-small`, so a job parameter
cannot select different remote code.

## Files

- `container/`: pinned CPU image and Batch entrypoint
- `tools/generate_notebooks.py`: deterministic notebook generator
- `lab1-progen-deployment.ipynb`: generated at the repository root
- `lab1-progen-inference.ipynb`: generated at the repository root

## Data contract

The inference notebook writes generated FASTA files to
`lab1-progen/designs/<run-id>/`. Lab 2 reads that prefix when
`DESIGN_SOURCE = "progen2"`. The deployment notebook also uploads the common
target structure to `lab1-binder-design/target/target.pdb`, which Labs 3 and 5
use when they test candidate-target interaction hypotheses.

## Validation status

The pinned image built successfully in remote CodeBuild on 2026-12-03. Five
parallel CPU Batch jobs ran on the standard C-family compute environment and
wrote ten 100-residue FASTA records. The job definition used two vCPUs and
6,144 MiB per job. `data/precomputed/lab1-progen/provenance.json` records the
model revision, image digests, parameters, and output checksums used for the
event fallback.
