#!/usr/bin/env python3
"""Prepare ProteinMPNN inputs for RFdiffusion binder backbones.

RFdiffusion writes the diffused (designed) chain as poly-glycine, so the chain
whose residues are all GLY is the binder. This script finds that chain in each
backbone, records it, and writes the ProteinMPNN chain-assignment JSONL so that
only the binder chain is redesigned while the target chain stays fixed.

Usage: mpnn_prep.py <rfd_output_dir> <parsed.jsonl> <assigned.jsonl> <designed_chains.json>
"""
import json
import subprocess
import sys
from pathlib import Path

rfd_dir, parsed_jsonl, assigned_jsonl, designed_json = sys.argv[1:5]
helpers = Path("/opt/ProteinMPNN/helper_scripts")


def chains_and_glycine_only(pdb_path):
    chains = {}
    for line in open(pdb_path):
        if not line.startswith("ATOM"):
            continue
        chain = line[21]
        resname = line[17:20].strip()
        chains.setdefault(chain, set()).add(resname)
    return {c: (names == {"GLY"}) for c, names in chains.items()}


designed = {}
for pdb in sorted(Path(rfd_dir).glob("*.pdb")):
    flags = chains_and_glycine_only(pdb)
    gly_chains = [c for c, only_gly in flags.items() if only_gly]
    if len(gly_chains) != 1:
        raise SystemExit(f"{pdb.name}: expected exactly one poly-GLY (designed) chain, found {gly_chains} in {sorted(flags)}")
    chain_order = sorted(flags)
    designed[pdb.stem] = {"chain": gly_chains[0], "index": chain_order.index(gly_chains[0]), "chains": chain_order}

if not designed:
    raise SystemExit(f"no PDB files found in {rfd_dir}")

design_chains = sorted({d["chain"] for d in designed.values()})
if len(design_chains) != 1:
    raise SystemExit(f"designed chain differs between backbones: {design_chains}")

subprocess.run([sys.executable, str(helpers / "parse_multiple_chains.py"),
                "--input_path", rfd_dir, "--output_path", parsed_jsonl], check=True)
subprocess.run([sys.executable, str(helpers / "assign_fixed_chains.py"),
                "--input_path", parsed_jsonl, "--output_path", assigned_jsonl,
                "--chain_list", design_chains[0]], check=True)

with open(designed_json, "w") as fh:
    json.dump(designed, fh, indent=2)
print(f"designed chain {design_chains[0]} in {len(designed)} backbone(s); wrote {assigned_jsonl}")
