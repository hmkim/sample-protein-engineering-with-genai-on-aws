# Lab 1 input: target structure

Binder design needs a **target** (the protein the binder should bind) and a set
of **hotspot residues** (the residues on the target that the binder should
contact). Both are prepared by the deployment notebook
`lab1-binder-design-deployment.ipynb`; this folder holds the local copies it
writes.

## Target source

The deployment notebook downloads a public structure from the RCSB Protein Data
Bank and keeps chain A only:

- PDB ID `5O45` (PD-L1), downloaded from
  `https://files.rcsb.org/download/5O45.pdb`
- Biopython (`PDBParser` + a `Select` subclass) extracts chain A and writes
  `target.pdb`
- `target.pdb` is uploaded to
  `s3://workshop-data-<account_id>/lab1-binder-design/target/target.pdb`

Files written here at run time:

- `5O45.pdb` — the raw download
- `target.pdb` — chain A only, the file used by the design jobs

## Hotspots are a per-project choice

The default hotspots in the notebook are `A56,A115,A123`. These, and the target
`5O45`, are illustrative so the lab runs end to end. For real work, pick a
target structure and the hotspot residues that matter for your binding site;
the hotspot string is passed to RFdiffusion as the residues the binder backbone
should sit against.
