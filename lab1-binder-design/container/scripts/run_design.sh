#!/usr/bin/env bash
# Entrypoint for one AWS Batch binder-design job: RFdiffusion then ProteinMPNN.
# Argument contract (see ../../README.md):
#   1 S3_TARGET_PATH   s3:// URI of the target PDB (one chain)
#   2 HOTSPOTS         comma-separated target residues, e.g. A56,A115,A123
#   3 NUM_DESIGNS      backbones to generate in this job
#   4 SEQS_PER_DESIGN  ProteinMPNN sequences per backbone
#   5 BATCH_ID         identifier used in output keys
#   6 S3_OUTPUT_PATH   s3:// prefix for results
# Optional env: BINDER_LENGTH (RFdiffusion length or range, default 65-80),
#               DIFFUSER_T (timesteps, default 50), MPNN_TEMP (default 0.1).
set -euxo pipefail

if [ "$#" -ne 6 ]; then
  echo "Usage: $0 <S3_TARGET_PATH> <HOTSPOTS> <NUM_DESIGNS> <SEQS_PER_DESIGN> <BATCH_ID> <S3_OUTPUT_PATH>" >&2
  exit 1
fi

S3_TARGET_PATH="$1"
HOTSPOTS="$2"
NUM_DESIGNS="$3"
SEQS_PER_DESIGN="$4"
BATCH_ID="$5"
S3_OUTPUT_PATH="$6"
BINDER_LENGTH="${BINDER_LENGTH:-65-80}"
DIFFUSER_T="${DIFFUSER_T:-50}"
MPNN_TEMP="${MPNN_TEMP:-0.1}"

WORK="/tmp/${BATCH_ID}"
mkdir -p "${WORK}/rfd" "${WORK}/mpnn" /tmp/schedules

# 1. Fetch the target structure.
aws s3 cp "${S3_TARGET_PATH}" "${WORK}/target.pdb"

# 2. Work out the target chain and its residue range for the contig string.
#    The contig keeps the whole target chain fixed and diffuses a new binder
#    chain of BINDER_LENGTH residues: [<chain><first>-<last>/0 <length>].
read -r TARGET_CHAIN FIRST_RES LAST_RES < <(python3.9 - "${WORK}/target.pdb" <<'PY'
import sys
chain, first, last = None, None, None
for line in open(sys.argv[1]):
    if line.startswith("ATOM"):
        c = line[21]
        if chain is None:
            chain = c
        if c != chain:
            continue
        resnum = int(line[22:26])
        first = resnum if first is None else min(first, resnum)
        last = resnum if last is None else max(last, resnum)
if chain is None:
    raise SystemExit("no ATOM records in target PDB")
print(chain, first, last)
PY
)
CONTIG="[${TARGET_CHAIN}${FIRST_RES}-${LAST_RES}/0 ${BINDER_LENGTH}]"
echo "target chain ${TARGET_CHAIN} residues ${FIRST_RES}-${LAST_RES}; contig ${CONTIG}; hotspots ${HOTSPOTS}"

# 3. RFdiffusion: generate binder backbones against the target hotspots.
cd /app/RFdiffusion
python3.9 scripts/run_inference.py \
  inference.output_prefix="${WORK}/rfd/binder" \
  inference.input_pdb="${WORK}/target.pdb" \
  inference.model_directory_path=/app/RFdiffusion/models \
  inference.schedule_directory_path=/tmp/schedules \
  "contigmap.contigs=${CONTIG}" \
  "ppi.hotspot_res=[${HOTSPOTS}]" \
  inference.num_designs="${NUM_DESIGNS}" \
  diffuser.T="${DIFFUSER_T}"

# 4. ProteinMPNN: design sequences for the binder chain only (target fixed).
python3.9 /opt/scripts/mpnn_prep.py "${WORK}/rfd" "${WORK}/parsed.jsonl" "${WORK}/assigned.jsonl" "${WORK}/designed_chains.json"
python3.9 /opt/ProteinMPNN/protein_mpnn_run.py \
  --jsonl_path "${WORK}/parsed.jsonl" \
  --chain_id_jsonl "${WORK}/assigned.jsonl" \
  --out_folder "${WORK}/mpnn" \
  --num_seq_per_target "${SEQS_PER_DESIGN}" \
  --sampling_temp "${MPNN_TEMP}" \
  --batch_size 1 \
  --seed 37

# 5. Collate ProteinMPNN output into one FASTA per batch using the data contract:
#    id design_<batch_id>_<n>_seq<k>, description backbone=<pdb file name> plus
#    ProteinMPNN's own score fields. ProteinMPNN writes one .fa per backbone; the
#    first record echoes the input, later records are designs; chains are joined
#    with "/" in alphabetical chain order, so the binder segment index comes from
#    designed_chains.json.
python3.9 - "$WORK" "$BATCH_ID" <<'PY'
import glob, json, os, sys
work, batch_id = sys.argv[1], sys.argv[2]
designed = json.load(open(os.path.join(work, "designed_chains.json")))
out = os.path.join(work, f"{batch_id}.fasta")
written = 0
with open(out, "w") as w:
    for n, fa in enumerate(sorted(glob.glob(os.path.join(work, "mpnn", "seqs", "*.fa")))):
        stem = os.path.splitext(os.path.basename(fa))[0]
        seg = designed.get(stem, {}).get("index", -1)
        records, header, seq = [], None, []
        for line in open(fa):
            line = line.rstrip()
            if line.startswith(">"):
                if header is not None:
                    records.append((header, "".join(seq)))
                header, seq = line[1:], []
            elif line:
                seq.append(line)
        if header is not None:
            records.append((header, "".join(seq)))
        for k, (header, sequence) in enumerate(records[1:], start=1):
            binder = sequence.split("/")[seg]
            w.write(f">design_{batch_id}_{n}_seq{k} backbone={stem}.pdb,{header.replace(' ', '')}\n")
            w.write(binder + "\n")
            written += 1
print(f"wrote {out} with {written} designed sequences")
PY

# 6. Upload designed sequences, backbones and the chain map.
aws s3 cp "${WORK}/${BATCH_ID}.fasta" "${S3_OUTPUT_PATH}/${BATCH_ID}.fasta"
aws s3 cp "${WORK}/designed_chains.json" "${S3_OUTPUT_PATH}/backbones/${BATCH_ID}/designed_chains.json"
#    Only the final backbones are kept; the per-step trajectory PDBs under traj/
#    are large (about 4 MB each) and not needed downstream.
aws s3 cp "${WORK}/rfd/" "${S3_OUTPUT_PATH}/backbones/${BATCH_ID}/" --recursive --exclude "*" --include "*.pdb" --exclude "traj/*"
