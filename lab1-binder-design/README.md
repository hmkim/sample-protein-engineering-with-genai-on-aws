# Lab 1: Binder design on AWS Batch (RFdiffusion + ProteinMPNN)

Replaces the former ProGen2 lab. The container runs RFdiffusion (backbone
design, BSD licensed) followed by ProteinMPNN (sequence design, MIT licensed)
on GPU instances managed by AWS Batch.

## Container contract

`scripts/run_design.sh` is the container entrypoint. AWS Batch passes it, in order:

1. `S3_TARGET_PATH`  — s3:// URI of the target structure PDB
2. `HOTSPOTS`        — comma-separated target residues the binder should contact (e.g. `A59,A62,A66`)
3. `NUM_DESIGNS`     — backbones to generate in this job
4. `SEQS_PER_DESIGN` — ProteinMPNN sequences per backbone
5. `BATCH_ID`        — identifier used in the output key
6. `S3_OUTPUT_PATH`  — s3:// prefix for results

It downloads the target, runs RFdiffusion then ProteinMPNN, and uploads
`<BATCH_ID>.fasta` (designed sequences) and the backbone PDBs to `S3_OUTPUT_PATH`.

## Status

NOT YET BUILT OR RUN ON GPU. The Dockerfile and scripts are the starting point
for the 2026-12 redesign and must be built and run once on a GPU instance (g5/g6)
before the lab is used. RFdiffusion has non-trivial build dependencies
(SE3Transformer, DGL); prefer the upstream RFdiffusion Docker recipe as the base
and layer ProteinMPNN on top. See:

- RFdiffusion: https://github.com/RosettaCommons/RFdiffusion (docker/ and env/)
- ProteinMPNN: https://github.com/dauparas/ProteinMPNN
