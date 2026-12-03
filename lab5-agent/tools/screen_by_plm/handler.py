"""Gateway tool Lambda: screen designed sequences with protein language models.

Tool:
  screen_by_plm(top_n, reference_sequence?)
      Read the Lab 1 designs, embed each sequence with the ESM-2 and SaProt
      SageMaker endpoints, rank them, write the Lab 2 outputs, and return the
      ranked top list. Runs synchronously because the endpoints are fast.

SCAFFOLD: the endpoint request/response shape and the ranking choice have not
been run end to end. Validate before an event.
"""

import csv
import io
import json
import math
import os

import boto3

import common

ESM2_ENDPOINT = os.environ.get("ESM2_ENDPOINT", "esm2-650m-endpoint")
SAPROT_ENDPOINT = os.environ.get("SAPROT_ENDPOINT", "saprot-650m-endpoint")


def _runtime():
    return boto3.client("sagemaker-runtime", region_name=common.region())


def _embed(endpoint, sequence):
    """Call one endpoint and return the mean-pooled embedding vector."""
    response = _runtime().invoke_endpoint(
        EndpointName=endpoint,
        ContentType="application/json",
        Accept="application/json",
        Body=json.dumps({"sequence": sequence, "mode": "embeddings"}),
    )
    payload = json.loads(response["Body"].read())
    return payload["embeddings"][0]


def _cosine_distance(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 1.0
    return 1.0 - dot / (na * nb)


def _load_designs():
    """Read every Lab 1 design FASTA into a list of (id, sequence)."""
    designs = []
    for key in common.s3_list_keys(common.LAB1_DESIGNS_PREFIX + "/"):
        if not key.endswith(".fasta"):
            continue
        designs.extend(common.parse_fasta(common.s3_read_text(key)))
    return designs


def screen_by_plm(event):
    top_n = common.require_int(event, "top_n", 1, 50)
    reference = event.get("reference_sequence")
    if reference is not None and not isinstance(reference, str):
        raise ValueError("reference_sequence must be a string")

    designs = _load_designs()
    if not designs:
        return common.error(
            "No Lab 1 designs found. Run design_binders first and wait for the jobs to finish."
        )

    rows = []
    if reference:
        ref_esm = _embed(ESM2_ENDPOINT, reference)
        ref_saprot = _embed(SAPROT_ENDPOINT, reference)
        for design_id, seq in designs:
            d_esm = _cosine_distance(ref_esm, _embed(ESM2_ENDPOINT, seq))
            d_saprot = _cosine_distance(ref_saprot, _embed(SAPROT_ENDPOINT, seq))
            rows.append({
                "design_id": design_id,
                "sequence": seq,
                "esm2_distance": d_esm,
                "saprot_distance": d_saprot,
                "mean_distance": (d_esm + d_saprot) / 2.0,
            })
        # Closer to the reference ranks higher.
        rows.sort(key=lambda r: r["mean_distance"])
    else:
        # With no reference there is nothing to rank against. Embed each
        # sequence (so the endpoints are exercised) and keep file order.
        for design_id, seq in designs:
            _embed(ESM2_ENDPOINT, seq)
            _embed(SAPROT_ENDPOINT, seq)
            rows.append({
                "design_id": design_id,
                "sequence": seq,
                "esm2_distance": None,
                "saprot_distance": None,
                "mean_distance": None,
            })

    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank

    top = rows[:top_n]

    # Write the Lab 2 outputs: top_candidates.fasta and scores.csv.
    fasta = "".join(f">{r['design_id']}\n{r['sequence']}\n" for r in top)
    common.s3_write_text(f"{common.LAB2_PREFIX}/top_candidates.fasta", fasta)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["design_id", "esm2_distance", "saprot_distance", "mean_distance", "rank"])
    for r in rows:
        writer.writerow([
            r["design_id"], r["esm2_distance"], r["saprot_distance"],
            r["mean_distance"], r["rank"],
        ])
    common.s3_write_text(f"{common.LAB2_PREFIX}/scores.csv", buffer.getvalue())

    return common.ok({
        "screened": len(rows),
        "reference_used": bool(reference),
        "top": [
            {"design_id": r["design_id"], "rank": r["rank"], "mean_distance": r["mean_distance"]}
            for r in top
        ],
        "top_candidates_key": f"{common.LAB2_PREFIX}/top_candidates.fasta",
        "scores_key": f"{common.LAB2_PREFIX}/scores.csv",
    })


_DISPATCH = {"screen_by_plm": screen_by_plm}


def lambda_handler(event, context):
    name = common.tool_name(context)
    handler = _DISPATCH.get(name)
    if handler is None:
        return common.error(f"unknown tool: {name}")
    try:
        return handler(event or {})
    except Exception as exc:  # noqa: BLE001
        return common.error(exc)
