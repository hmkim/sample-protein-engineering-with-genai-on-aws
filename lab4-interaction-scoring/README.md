# Lab 4: Interaction scoring with ipSAE

Scores each predicted candidate-target complex from Lab 3 and ranks the
interaction hypotheses. The notebook `lab4-ipsae-scoring.ipynb` at the repository root
drives this lab.

## What it does

For every candidate complex produced in Lab 3 it:

1. Reads the predicted structure (`<design_id>_model_0.cif`) and the predicted
   aligned error array (`pae_<design_id>_model_0.npz`).
2. Runs `ipsae.py` with a PAE cutoff of 10 and a distance cutoff of 10 to
   compute ipSAE for the target-candidate chain pair.
3. Reads ipTM from the Lab 3 confidence JSON
   (`confidence_<design_id>_model_0.json`, `iptm` key).
4. Ranks the candidates by ipSAE then ipTM and writes the ranked list.

No endpoint, job, or workflow is used. The script runs in the notebook in
seconds.

## Scoring tool

ipSAE (interface predicted scored aligned error) is a single Python script
published by the Dunbrack Lab under the MIT license:
https://github.com/DunbrackLab/IPSAE

The notebook clones it into `./IPSAE`, checks out the pinned commit
`6174cf9e71cb1bd660cc805856a18c4871a6dec3` (MIT license, upstream `main` when
reviewed), and calls it as:

    python ipsae.py <pae_file> <structure_file> <pae_cutoff> <dist_cutoff>

ipSAE version 4 accepts Boltz structures: the PAE `.npz` file paired with the
`.cif` (or `.pdb`) structure. For each run it writes a summary file
`<structure_stem>_<pae>_<dist>.txt` next to the structure, a per-residue file
`*_byres.txt`, and a PyMOL script `*.pml`. The summary lists one row per
chain-pair direction plus a `max` row; the notebook reads the `max` row ipSAE
for chains A (target) and B (candidate).

## S3 data contract

`{bucket}` is `workshop-data-{account_id}`.

Reads:

- `s3://{bucket}/lab3-complex/results/<run_id>/...` — per candidate
  `<design_id>_model_0.cif`, `pae_<design_id>_model_0.npz`,
  `confidence_<design_id>_model_0.json`

Writes:

- `s3://{bucket}/lab4-scoring/ranked_candidates.csv` — columns `design_id`,
  `run_id`, `iptm`, `ipsae`, `rank`

## External downloads

- `git clone https://github.com/DunbrackLab/IPSAE.git`, then `git checkout` of the pinned commit above
- Python packages via pip: `biotite`, `py3Dmol`, `numpy`, `pandas`

## Reading the scores

ipTM is the structure model's confidence in the relative placement of the
chains. ipSAE is an interaction score derived from the PAE array, built to be
less diluted by chain length than ipTM. Treat ipSAE around 0.5 or higher and
ipTM above 0.7 as rough encouraging signals, not pass/fail thresholds.

## Status

The GPU and default CPU paths have been run against real Boltz-2 output. In the
default-path validation, the notebook selected one explicit HealthOmics run,
scored its three ProGen2 candidates, and wrote the run-scoped CSV. All three
ipSAE values were 0.0 and ipTM ranged from 0.104 to 0.220. These low values are
an expected result for target-blind candidates and show why the scores must be
used as prioritization signals rather than binding claims.
