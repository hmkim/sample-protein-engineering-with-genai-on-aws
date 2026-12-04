# Lab 3: Candidate-target complex prediction with Boltz-2 on AWS HealthOmics

Boltz-2 (MIT licensed) predicts the structure of each candidate-target complex. It runs as an AWS HealthOmics private
Nextflow workflow with one GPU task per candidate. The notebook
`lab3-boltz-on-healthomics.ipynb` at the repository root drives the lab.

For protein-protein complexes the usable outputs are the complex structure,
ipTM (interface predicted TM-score) and the PAE matrix (predicted aligned error).
The Boltz-2 affinity module applies to small-molecule ligands only and is not
used here.

## Layout

| Path | Purpose |
| --- | --- |
| `download-model.sh` | Creates an isolated virtual environment with `huggingface_hub==1.8.0` and downloads the reviewed Boltz-2 model revision `6fdef46d763fee7fbb83ca5501ccceff43b85607` |
| `container/Dockerfile` | CUDA 12.9 Amazon Linux 2023 image with `boltz[cuda]==2.2.1` in `/opt/venv` |
| `container/build.sh` | Creates the `boltz2` ECR repository, sets the HealthOmics pull policy, uses the SageMaker Docker proxy settings when detected, builds the image, and pushes it under an immutable `boltz2-<git SHA>` tag. The repository uses immutable tags and an existing tag is never rebuilt. Region comes from `AWS_REGION` or `aws configure get region` |
| `container/image-tag.sh` | Prints the image tag (`boltz2-` plus the 12-character SHA of the last commit that changed `container/`). It fails when `container/` has uncommitted changes; set `BOLTZ_IMAGE_TAG` to override. The notebook calls it so the workflow uses the same tag |
| `container/omics-ecr-repo-policy.json` | ECR repository policy that lets `omics.amazonaws.com` pull the image |
| `definition/main.nf` | Nextflow DSL2 workflow: one `Boltz2Predict` task per `*.yaml` under `input_dir` |
| `definition/nextflow.config` | Parameter defaults and container mapping. `ModelS3Location` and `ECRImageURI` are placeholders the notebook replaces in a working copy with the immutable image tag |
| `definition/config.yaml` | Workflow metadata: engine, parameter template, 1200 GiB static storage, GPU accelerators |
| `input/example.yaml` | Example Boltz-2 input with two protein chains in single-sequence mode |

## Workflow contract

Parameters:

- `input_dir` (required): S3 prefix with one Boltz YAML per candidate. Chain A is the target, chain B the candidate.
- `boltz_parameters` (optional, defaults to the patched `nextflow.config` value): S3 prefix with `boltz2_conf.ckpt`, `boltz2_aff.ckpt` and `mols.tar`.
- `use_msa_server` (optional, default `false`): pass `--use_msa_server` to Boltz. This sends sequences to the public ColabFold MSA server and needs outbound internet access, which HealthOmics tasks do not have by default. Inputs must also omit the `msa` field for the server to be used.

Each task publishes to `<outputUri>/<runId>/pubdir/<yaml basename>/`:

- `<name>_model_0.cif`: predicted complex structure (mmCIF)
- `confidence_<name>_model_0.json`: `confidence_score`, `ptm`, `iptm`, `complex_plddt` and per-chain values
- `pae_<name>_model_0.npz`: full PAE matrix (`--write_full_pae`)
- `plddt_<name>_model_0.npz`: per-token pLDDT

Task resources: 4 vCPU, 16 GiB memory, one GPU from the `nvidia-l4-a10g`
accelerator bundle (G5 or G6, whichever has capacity). Change it to `nvidia-l40s`
(G6e) for faster predictions.

## Model weights

```bash
bash ~/sample-protein-engineering-with-genai-on-aws/lab3-complex-prediction/download-model.sh
```

The script uses `huggingface_hub==1.8.0` in an isolated virtual environment and
pins the model repository to revision
`6fdef46d763fee7fbb83ca5501ccceff43b85607`. The notebook syncs the downloaded
folder to `s3://workshop-data-<account-id>/lab3-complex/model/`.
The task links the checkpoints into a writable cache directory and extracts
`mols.tar` (the CCD molecule library) there before running `boltz predict`.

## Status

Both workshop paths have been validated in live HealthOmics runs. In the latest
Workshop Studio event, the default path submitted five ProGen2 candidates and
all five GPU tasks completed with the expected CIF, PAE, and confidence files.
The workflow runs offline with the pinned checkpoints and `mols.tar`. The scores
are model-derived prioritization signals and are not evidence of binding.
