"""Gateway tool Lambda: score and rank the predicted complexes.

Tool:
  score_interaction(run_id)
      If the Lab 4 ranked table already exists, return it. Otherwise read the
      ipTM values from the Lab 3 confidence JSON files for the run, rank by
      ipTM, and tell the caller to run the Lab 4 notebook for ipSAE.

ipSAE needs the PAE arrays and the structures parsed with a structure library,
which is heavy for a Lambda, so this tool does not compute ipSAE itself.

SCAFFOLD: the results layout and the confidence JSON key have not been run end
to end. Validate before an event.
"""

import csv
import io
import json

import common


def _read_ranked_csv():
    text = common.s3_read_text(common.LAB4_RANKED_KEY)
    reader = csv.DictReader(io.StringIO(text))
    return [row for row in reader]


def _iptm_from_results(run_id):
    """Read ipTM per candidate from the Lab 3 confidence JSON files."""
    prefix = f"{common.LAB3_RESULTS_PREFIX}/{run_id}/"
    keys = common.s3_list_keys(prefix)
    if not keys:
        # Fall back to the whole results tree when the run id is not in the path.
        keys = common.s3_list_keys(common.LAB3_RESULTS_PREFIX + "/")
    rows = []
    for key in keys:
        name = key.rsplit("/", 1)[-1]
        if not (name.startswith("confidence_") and name.endswith("_model_0.json")):
            continue
        design_id = name[len("confidence_"):-len("_model_0.json")]
        try:
            iptm = json.loads(common.s3_read_text(key)).get("iptm")
        except Exception:  # noqa: BLE001
            iptm = None
        rows.append({"design_id": design_id, "run_id": run_id, "iptm": iptm})
    return rows


def score_interaction(event):
    run_id = event.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("run_id must be a non-empty string")

    if common.s3_object_exists(common.LAB4_RANKED_KEY):
        return common.ok({
            "source": "lab4_ranked_candidates",
            "ranked_key": common.LAB4_RANKED_KEY,
            "candidates": _read_ranked_csv(),
        })

    rows = _iptm_from_results(run_id)
    if not rows:
        return common.error(
            "No complex results found for this run. Check predict_complex_status first."
        )

    # Rank by ipTM descending; None sorts last.
    rows.sort(key=lambda r: (r["iptm"] is None, -(r["iptm"] or 0.0)))
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
        row["ipsae"] = None

    return common.ok({
        "source": "iptm_only",
        "note": (
            "ipSAE was not computed here. Run the Lab 4 notebook (lab4-ipsae-scoring.ipynb) "
            "to add ipSAE and write lab4-scoring/ranked_candidates.csv. These ranks use ipTM only."
        ),
        "candidates": rows,
    })


_DISPATCH = {"score_interaction": score_interaction}


def lambda_handler(event, context):
    name = common.tool_name(context)
    handler = _DISPATCH.get(name)
    if handler is None:
        return common.error(f"unknown tool: {name}")
    try:
        return handler(event or {})
    except Exception as exc:  # noqa: BLE001
        return common.error(exc)
