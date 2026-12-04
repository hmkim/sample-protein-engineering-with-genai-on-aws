# Lab 2: Screen protein candidates on SageMaker AI

Lab 2 serves ESM-2 and SaProt as SageMaker AI real-time endpoints. It supports
two Lab 1 sources:

- `DESIGN_SOURCE=progen2` is the Workshop Studio default. ProGen2 produces no
  backbone, so SaProt receives masked 3Di structure tokens as a diagnostic and
  ESM-2 alone ranks candidates by reference-sequence similarity.
- `DESIGN_SOURCE=binder_design` loads the target-conditioned GPU designs and
  their PDB backbones. Foldseek derives 3Di tokens, and the notebook combines
  ESM-2 and SaProt ranks.

Embedding similarity is not binding strength. The selected sequences are
candidate-target interaction hypotheses for the Boltz-2 step.

## Models

- **ESM-2 650M** (`facebook/esm2_t33_650M_UR50D`, MIT): sequence-only.
- **SaProt 650M** (`westlake-repl/SaProt_650M_AF2`, MIT): amino-acid plus
  Foldseek 3Di structure tokens. `#` represents a missing structure token.

Both models use the ESM architecture and load through `EsmTokenizer` and
`EsmForMaskedLM`.

## Inference code

`code/esm2/inference.py` and `code/saprot/inference.py` implement the SageMaker
`model_fn`, `input_fn`, `predict_fn`, and `output_fn` contract.

- Request: `{"sequence": "<AA or SA sequence>", "mode": "embeddings"}`
- Response: `{"embeddings": [[...]]}` containing the mean-pooled final hidden
  state with BOS and EOS positions excluded.

The model ID is passed in `PLM_MODEL_ID`. Each endpoint downloads its pinned
Transformers dependency and model weights from Hugging Face when the container
starts; the SageMaker model artifact is an empty placeholder tarball.

## Notebooks

- `lab2-plm-screening-deployment.ipynb` deploys both endpoints. CPU mode is the
  default and tries `ml.m5.2xlarge`, `ml.m6i.2xlarge`, then `ml.r5.xlarge`.
  Set `WORKSHOP_COMPUTE_MODE=gpu` only in a CustomerProvided account with quota.
- `lab2-plm-screening-inference.ipynb` loads the selected Lab 1 source, creates
  structure-aware input when backbones exist, ranks the candidates, and writes
  the handoff files for Lab 3. The final cell does not delete the endpoints by
  default (`DELETE_ENDPOINTS = False`), because Lab 5 calls them. Set it to
  `True`, or call `delete_plm_endpoints()`, when the whole workshop is finished.

## S3 contract

Reads one of:

- `s3://workshop-data-<account-id>/lab1-progen/designs/<run-id>/*.fasta`
- `s3://workshop-data-<account-id>/lab1-binder-design/designs/*.fasta`
- `s3://workshop-data-<account-id>/lab1-binder-design/designs/backbones/**/*.pdb`

Writes:

- `s3://workshop-data-<account-id>/lab2-plm-screening/top_candidates.fasta`
- `s3://workshop-data-<account-id>/lab2-plm-screening/scores.csv`

## Validation status

Both GPU and CPU endpoint modes have been executed in a live AWS account. On
2026-12-03, ESM-2 and SaProt each deployed on `ml.m5.2xlarge`, returned
1,280-dimensional embeddings, and answered a smoke request in 1.534 seconds and
1.057 seconds respectively. The ProGen2 source branch screened ten candidates,
used ESM-2-only ranking because no backbones were present, and wrote five top
candidates plus `scores.csv` for Lab 3.

Sources:

- ESM-2: https://github.com/facebookresearch/esm
- SaProt: https://github.com/westlake-repl/SaProt
- Foldseek: https://github.com/steineggerlab/foldseek
