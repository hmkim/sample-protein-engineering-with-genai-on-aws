"""Generate protein sequences with one pinned ProGen2 snapshot."""

import argparse
import json
import os
import re
from urllib.parse import urlparse

import boto3
import torch
from Bio import SeqIO
from Bio.Seq import Seq
from Bio.SeqRecord import SeqRecord
from tokenizers import Tokenizer
from transformers import AutoModelForCausalLM

AMINO_ACIDS = frozenset("ACDEFGHIKLMNPQRSTVWY")
PINNED_MODEL_ID = "hugohrban/progen2-small"
PINNED_REVISION = "43237a0b733c6629226a079266d2985c9fdce9b7"


def _s3_location(uri):
    parsed = urlparse(uri)
    if parsed.scheme != "s3" or not parsed.netloc or not parsed.path.lstrip("/"):
        raise ValueError(f"expected an s3://bucket/key URI, got {uri!r}")
    return parsed.netloc, parsed.path.lstrip("/")


def _clean_sequence(decoded, prompt):
    """Remove ProGen control tokens and reject truncated or empty output."""
    sequence = "".join(ch for ch in decoded.upper() if ch in AMINO_ACIDS)
    minimum = max(len(prompt) + 1, 20)
    if len(sequence) < minimum:
        raise ValueError(
            f"model returned only {len(sequence)} amino acids; expected at least {minimum}"
        )
    return sequence


def _load_model(model_id):
    if model_id != PINNED_MODEL_ID:
        raise ValueError(
            f"model_id must be the reviewed model {PINNED_MODEL_ID!r}, got {model_id!r}"
        )
    local_path = os.environ.get("PROGEN_MODEL_PATH")
    if not local_path or not os.path.isdir(local_path):
        raise RuntimeError("the pinned ProGen2 snapshot is missing from PROGEN_MODEL_PATH")

    model = AutoModelForCausalLM.from_pretrained(
        local_path,
        revision=PINNED_REVISION,
        trust_remote_code=True,
        local_files_only=True,
    )
    tokenizer = Tokenizer.from_file(os.path.join(local_path, "tokenizer.json"))
    tokenizer.no_padding()
    return model, tokenizer


def run_model(
    model_id,
    s3_input_params_path,
    batch_id,
    batch_size,
    batch_number,
    s3_output_path,
    output_file,
):
    model, tokenizer = _load_model(model_id)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = model.to(device)
    model.eval()

    s3 = boto3.client("s3")
    params_bucket, params_key = _s3_location(s3_input_params_path)
    params_file = "/tmp/inference-params.json"
    s3.download_file(params_bucket, params_key, params_file)
    with open(params_file, encoding="utf-8") as stream:
        configurations = json.load(stream)["inference-params"]

    start = batch_size * batch_number
    stop = min(start + batch_size, len(configurations))
    if start >= len(configurations):
        raise ValueError(
            f"batch {batch_number} starts at {start}, but only "
            f"{len(configurations)} configurations exist"
        )

    records = []
    for config in configurations[start:stop]:
        prompt_id = config["prompt_id"]
        prompt = config["prompt"].upper()
        if not re.fullmatch(r"[ACDEFGHIKLMNPQRSTVWY]+", prompt):
            raise ValueError(f"{prompt_id}: prompt contains unsupported amino-acid letters")

        seed = int(config.get("seed", 0))
        torch.manual_seed(seed)
        # ProGen2 uses the character "1" as its N-terminal control token.
        input_ids = torch.tensor(tokenizer.encode("1" + prompt).ids, device=device)
        pad_token_id = tokenizer.encode("<|pad|>").ids[0]

        with torch.no_grad():
            output = model.generate(
                input_ids.unsqueeze(0),
                max_length=int(config["max_length"]),
                temperature=float(config["temperature"]),
                top_p=float(config["top_p"]),
                top_k=int(config["top_k"]),
                num_return_sequences=1,
                do_sample=True,
                pad_token_id=pad_token_id,
            )

        sequence = _clean_sequence(tokenizer.decode(output[0].tolist()), prompt)
        print(f"{prompt_id}: generated {len(sequence)} residues on {device}")
        records.append(
            SeqRecord(
                Seq(sequence),
                id=prompt_id,
                description=(
                    f"source=progen2 batch={batch_id} seed={seed} "
                    f"model_revision={PINNED_REVISION} "
                    f"max_length={config['max_length']} "
                    f"temperature={config['temperature']} "
                    f"top_k={config['top_k']} top_p={config['top_p']} "
                    f"seed_prefix={prompt}"
                ),
            )
        )

    with open(output_file, "w", encoding="utf-8") as stream:
        SeqIO.write(records, stream, "fasta")

    output_bucket, output_prefix = _s3_location(s3_output_path + "/placeholder")
    output_key = output_prefix.rsplit("/", 1)[0] + f"/{batch_id}.fasta"
    s3.upload_file(output_file, output_bucket, output_key)
    print(f"uploaded s3://{output_bucket}/{output_key}")


def parse_arguments():
    parser = argparse.ArgumentParser(description="Run one ProGen2 Batch shard")
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--s3-input-params-path", required=True)
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--batch-size", type=int, required=True)
    parser.add_argument("--batch-number", type=int, required=True)
    parser.add_argument("--s3-output-path", required=True)
    parser.add_argument("--output-file", required=True)
    return parser.parse_args()


def main():
    args = parse_arguments()
    run_model(
        model_id=args.model_id,
        s3_input_params_path=args.s3_input_params_path,
        batch_id=args.batch_id,
        batch_size=args.batch_size,
        batch_number=args.batch_number,
        s3_output_path=args.s3_output_path,
        output_file=args.output_file,
    )


if __name__ == "__main__":
    main()
