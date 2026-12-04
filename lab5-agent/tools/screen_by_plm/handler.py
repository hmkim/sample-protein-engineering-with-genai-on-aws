"""Gateway tool Lambda: screen protein candidates with SageMaker PLMs.

The Lambda has no Foldseek binary or candidate backbone files, so it uses ESM-2
for ranking and sends masked 3Di tokens to SaProt as a diagnostic call. The Lab 2
notebook performs the full ESM-2 + SaProt ranking for GPU-path candidates that
have designed backbones.
"""

import csv
import io
import json
import math
import os
import re

import boto3

import common

ESM2_ENDPOINT = os.environ.get("ESM2_ENDPOINT", "esm2-650m-endpoint")
SAPROT_ENDPOINT = os.environ.get("SAPROT_ENDPOINT", "saprot-650m-endpoint")
DEFAULT_REFERENCE = os.environ.get("REFERENCE_SEQUENCE")
SOURCE_PREFIXES = {
    "progen2": common.PROGEN_DESIGNS_PREFIX,
    "binder_design": common.BINDER_DESIGNS_PREFIX,
}


def _runtime():
    return boto3.client("sagemaker-runtime", region_name=common.region())


def _embed(endpoint, sequence):
    response = _runtime().invoke_endpoint(
        EndpointName=endpoint,
        ContentType="application/json",
        Accept="application/json",
        Body=json.dumps({"sequence": sequence, "mode": "embeddings"}),
    )
    payload = json.loads(response["Body"].read())
    return payload["embeddings"][0]


def _masked_sa(sequence):
    return "".join(f"{residue}#" for residue in sequence)


def _cosine_distance(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 1.0
    return 1.0 - dot / (norm_a * norm_b)


def _load_candidates(source, run_id=None):
    prefix = SOURCE_PREFIXES[source]
    if source == "progen2" and run_id:
        prefix = f"{prefix}/{run_id}"
    prefix += "/"
    candidates = []
    for key in common.s3_list_keys(prefix):
        if key.endswith(".fasta"):
            candidates.extend(common.parse_fasta(common.s3_read_text(key)))
    return candidates


def screen_by_plm(event):
    top_n = common.require_int(event, "top_n", 1, 50)
    source = event.get("source", "progen2")
    if source not in SOURCE_PREFIXES:
        raise ValueError("source must be progen2 or binder_design")
    run_id = event.get("run_id")
    if source == "progen2" and not run_id:
        raise ValueError("run_id is required when source is progen2")
    if source != "progen2" and run_id is not None:
        raise ValueError("run_id is only supported when source is progen2")
    if run_id is not None and (
        not isinstance(run_id, str)
        or not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}", run_id)
    ):
        raise ValueError("run_id has an invalid format")
    reference = event.get("reference_sequence") or DEFAULT_REFERENCE
    if not isinstance(reference, str) or not reference:
        raise ValueError("reference_sequence is required when no default is configured")

    candidates = _load_candidates(source, run_id)
    if not candidates:
        location = SOURCE_PREFIXES[source] + (f"/{run_id}" if run_id else "")
        return common.error(
            f"No {source} candidates found under {location}. "
            "Run the matching Lab 1 generation step first."
        )

    ref_esm = _embed(ESM2_ENDPOINT, reference)
    rows = []
    for candidate_id, sequence in candidates:
        esm2_distance = _cosine_distance(
            ref_esm, _embed(ESM2_ENDPOINT, sequence)
        )
        rows.append(
            {
                "design_id": candidate_id,
                "sequence": sequence,
                "source": source,
                "backbone": None,
                "esm2_distance": esm2_distance,
                "saprot_distance": None,
            }
        )

    rows.sort(key=lambda row: row["esm2_distance"])
    for rank, row in enumerate(rows, start=1):
        row["esm2_rank"] = rank
        row["saprot_rank"] = None
        row["ranking_score"] = rank
    top = rows[:top_n]

    # SaProt is diagnostic in the Lambda path because Foldseek/backbones are not
    # packaged. Limit masked-token calls to the selected candidates and do not
    # fail the ESM-2 ranking when a diagnostic call fails.
    saprot_diagnostic_error = None
    try:
        ref_saprot = _embed(SAPROT_ENDPOINT, _masked_sa(reference))
        for row in top:
            row["saprot_distance"] = _cosine_distance(
                ref_saprot,
                _embed(SAPROT_ENDPOINT, _masked_sa(row["sequence"])),
            )
    except Exception as exc:  # noqa: BLE001 - optional diagnostic only
        saprot_diagnostic_error = str(exc)

    result_prefix = common.LAB2_PREFIX
    if run_id:
        result_prefix = f"{result_prefix}/runs/{run_id}"
    top_candidates_key = f"{result_prefix}/top_candidates.fasta"
    scores_key = f"{result_prefix}/scores.csv"

    fasta = "".join(
        f">{row['design_id']} source={source},ranking_method=esm2_only,"
        f"esm2_distance={row['esm2_distance']}\n{row['sequence']}\n"
        for row in top
    )
    common.s3_write_text(top_candidates_key, fasta)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "design_id", "source", "sequence", "backbone", "esm2_distance",
            "saprot_distance", "esm2_rank", "saprot_rank", "ranking_score",
            "ranking_method",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row["design_id"],
                row["source"],
                row["sequence"],
                row["backbone"],
                row["esm2_distance"],
                row["saprot_distance"],
                row["esm2_rank"],
                row["saprot_rank"],
                row["ranking_score"],
                "esm2_only",
            ]
        )
    common.s3_write_text(scores_key, buffer.getvalue())

    return common.ok(
        {
            "screened": len(rows),
            "source": source,
            "run_id": run_id,
            "reference_used": True,
            "ranking_method": "ESM-2 cosine distance to the reference",
            "scientific_scope": (
                "Embedding distance measures reference similarity, not target binding. "
                "SaProt used masked structure tokens only for the selected candidates "
                "and was not used to rank."
            ),
            "saprot_diagnostic_error": saprot_diagnostic_error,
            "top": [
                {
                    "design_id": row["design_id"],
                    "rank": row["esm2_rank"],
                    "esm2_distance": row["esm2_distance"],
                    "saprot_distance": row["saprot_distance"],
                }
                for row in top
            ],
            "top_candidates_key": top_candidates_key,
            "top_candidates_uri": f"s3://{common.bucket()}/{top_candidates_key}",
            "scores_key": scores_key,
            "scores_uri": f"s3://{common.bucket()}/{scores_key}",
        }
    )


_DISPATCH = {"screen_by_plm": screen_by_plm}


def lambda_handler(event, context):
    name = common.resolve_tool_name(event, context)
    handler = _DISPATCH.get(name)
    if handler is None:
        return common.error(f"unknown tool: {name}")
    try:
        return handler(event or {})
    except Exception as exc:  # noqa: BLE001
        return common.error(exc)
