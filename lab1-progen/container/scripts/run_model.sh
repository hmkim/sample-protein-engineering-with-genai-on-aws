#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -ne 6 ]; then
  echo "Usage: $0 <HF_MODEL_ID> <S3_INPUT_PARAMS_PATH> <BATCH_ID> <BATCH_SIZE> <BATCH_NUMBER> <S3_OUTPUT_PATH>" >&2
  exit 2
fi

python run_model.py \
  --model-id "$1" \
  --s3-input-params-path "$2" \
  --batch-id "$3" \
  --batch-size "$4" \
  --batch-number "$5" \
  --s3-output-path "${6%/}" \
  --output-file /tmp/output.fasta
