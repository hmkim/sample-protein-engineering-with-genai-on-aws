# Lab 2: Screen designs with protein language models on SageMaker AI

Replaces the former AMPLIFY lab. Lab 1 produces many designed binder sequences.
This lab embeds each sequence with two protein language models served as Amazon
SageMaker AI real-time endpoints, ranks the designs against a reference, and
keeps the top candidates for the complex prediction in Lab 3.

## Models

Two models are compared so the screen is not tied to a single view of a sequence:

- **ESM-2 650M** (`facebook/esm2_t33_650M_UR50D`, MIT license). Sequence-only
  baseline. Reads the amino acid sequence and returns a per-residue hidden state.
- **SaProt 650M** (`westlake-repl/SaProt_650M_AF2`, MIT license). Structure-aware.
  Reads a structure-aware (SA) sequence built from the amino acid sequence and the
  Foldseek 3Di tokens of the Lab 1 backbone.

Both use the ESM architecture and load with `EsmTokenizer` + `EsmForMaskedLM`.

## Inference code

`code/esm2/inference.py` and `code/saprot/inference.py` follow the SageMaker
`model_fn` / `input_fn` / `predict_fn` / `output_fn` contract.

- Request: `{"sequence": "<AA or SA sequence>", "mode": "embeddings"}`
- Response: `{"embeddings": [[...]]}`, the mean-pooled last hidden state with the
  BOS and EOS positions excluded.

The model id is passed to the container with the `PLM_MODEL_ID` environment
variable, and the weights download from the Hugging Face Hub at container start,
so the model artifact is an empty placeholder tarball.

## Notebooks

- `lab2-plm-screening-deployment.ipynb` (repo root) deploys both endpoints
  (`esm2-650m-endpoint`, `saprot-650m-endpoint`) on `ml.g5.2xlarge` with the
  PyTorch inference DLC and smoke-tests each.
- `lab2-plm-screening-inference.ipynb` (repo root) loads the Lab 1 designs,
  builds SA sequences with Foldseek, embeds the reference and designs with both
  models, ranks by mean rank of the two cosine distances, and writes the outputs.

## S3 contract

Reads:

- `s3://workshop-data-<account_id>/lab1-binder-design/designs/*.fasta`
- `s3://workshop-data-<account_id>/lab1-binder-design/designs/backbones/<batch_id>/*.pdb`

Writes:

- `s3://workshop-data-<account_id>/lab2-plm-screening/top_candidates.fasta`
- `s3://workshop-data-<account_id>/lab2-plm-screening/scores.csv`

## Status

NOT YET RUN ON GPU. The inference scripts, the PyTorch DLC version, the
transformers pins, the Foldseek binary on the Code Editor image, and the SaProt
tokenization have not been validated end to end. Build and run both notebooks
once on a GPU instance before the lab is used.

- ESM-2: https://github.com/facebookresearch/esm
- SaProt: https://github.com/westlake-repl/SaProt
- Foldseek: https://github.com/steineggerlab/foldseek
