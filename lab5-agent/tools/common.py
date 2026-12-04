"""Shared helpers for the gateway tool Lambda functions.

Each tool Lambda packages this module next to its handler.py. The handlers
dispatch on the tool name that AgentCore Gateway puts in the Lambda client
context and return plain JSON-serialisable dicts.

The original GPU-path Gateway event shape and AgentCore wiring were validated
end to end in a live AWS account. The new ProGen2 generator and source-aware
screening changes require a fresh validation run before an event.
"""

import json
import os
import re

import boto3

# S3 prefixes (the workshop S3 data contract). {bucket} is workshop-data-<account>.
PROGEN_DESIGNS_PREFIX = "lab1-progen/designs"
BINDER_DESIGNS_PREFIX = "lab1-binder-design/designs"
# Retained for the target-conditioned GPU tool.
LAB1_DESIGNS_PREFIX = BINDER_DESIGNS_PREFIX
LAB1_TARGET_KEY = "lab1-binder-design/target/target.pdb"
LAB2_PREFIX = "lab2-plm-screening"
LAB3_INPUT_PREFIX = "lab3-complex/input"
LAB3_MODEL_PREFIX = "lab3-complex/model"
LAB3_RESULTS_PREFIX = "lab3-complex/results"
LAB4_RANKED_KEY = "lab4-scoring/ranked_candidates.csv"

# Default hotspots on the example target, used when the model does not give any.
DEFAULT_HOTSPOTS = "A56,A115,A123"
# A hotspot is a chain letter followed by a residue number, comma separated.
HOTSPOT_PATTERN = re.compile(r"^[A-Za-z]\d+(,[A-Za-z]\d+)*$")

TOOL_NAME_DELIMITER = "___"


def region():
    """Region the Lambda runs in. AWS sets AWS_REGION in the runtime."""
    return os.environ.get("AWS_REGION") or boto3.Session().region_name


def bucket():
    """Workshop data bucket name from the BUCKET environment variable."""
    name = os.environ.get("BUCKET")
    if not name:
        raise ValueError("BUCKET environment variable is not set")
    return name


def tool_name(context):
    """Read the called tool name from the Lambda client context.

    Gateway sends it as "<targetName>___<toolName>"; return only the tool part.
    """
    custom = {}
    client_context = getattr(context, "client_context", None)
    if client_context is not None and getattr(client_context, "custom", None):
        custom = client_context.custom
    raw = custom.get("bedrockAgentCoreToolName", "")
    if TOOL_NAME_DELIMITER in raw:
        return raw.split(TOOL_NAME_DELIMITER, 1)[1]
    return raw


def resolve_tool_name(event, context):
    """Resolve the called tool name for Gateway and direct Lambda invocations.

    AgentCore Gateway passes the tool in the Lambda client context. Direct
    callers such as a Step Functions Task pass it as the `_tool` event field.
    The client context wins when both are present.
    """
    name = tool_name(context)
    if not name and isinstance(event, dict):
        name = str(event.get("_tool") or "")
    if TOOL_NAME_DELIMITER in name:
        name = name.split(TOOL_NAME_DELIMITER, 1)[1]
    return name


def require_int(event, key, low, high, default=None):
    """Read a bounded integer argument from the tool event."""
    if key not in event or event[key] is None:
        if default is not None:
            return default
        raise ValueError(f"missing required integer argument: {key}")
    try:
        value = int(event[key])
    except (TypeError, ValueError):
        raise ValueError(f"argument {key} must be an integer")
    if value < low or value > high:
        raise ValueError(f"argument {key} must be between {low} and {high}")
    return value


def clean_hotspots(event):
    """Return a validated hotspot string, or the default when none is given."""
    hotspots = event.get("hotspots")
    if not hotspots:
        return DEFAULT_HOTSPOTS
    hotspots = str(hotspots).replace(" ", "")
    if not HOTSPOT_PATTERN.match(hotspots):
        raise ValueError(
            "hotspots must be comma-separated chain+residue tokens, for example A56,A115"
        )
    return hotspots


def s3_client():
    return boto3.client("s3", region_name=region())


def s3_object_exists(key):
    client = s3_client()
    try:
        client.head_object(Bucket=bucket(), Key=key)
        return True
    except client.exceptions.ClientError:
        return False


def s3_list_keys(prefix):
    """List every object key under a prefix."""
    client = s3_client()
    keys = []
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket(), Prefix=prefix):
        for obj in page.get("Contents", []):
            keys.append(obj["Key"])
    return keys


def s3_read_text(key):
    client = s3_client()
    body = client.get_object(Bucket=bucket(), Key=key)["Body"].read()
    return body.decode("utf-8")


def s3_write_text(key, text):
    s3_client().put_object(Bucket=bucket(), Key=key, Body=text.encode("utf-8"))


def parse_fasta(text):
    """Parse FASTA text into a list of (id, sequence) pairs."""
    records = []
    header = None
    seq = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(">"):
            if header is not None:
                records.append((header, "".join(seq)))
            header = line[1:].split()[0]
            seq = []
        else:
            seq.append(line)
    if header is not None:
        records.append((header, "".join(seq)))
    return records


# Three-letter to one-letter amino acid codes for the minimal PDB reader.
_THREE_TO_ONE = {
    "ALA": "A", "ARG": "R", "ASN": "N", "ASP": "D", "CYS": "C",
    "GLN": "Q", "GLU": "E", "GLY": "G", "HIS": "H", "ILE": "I",
    "LEU": "L", "LYS": "K", "MET": "M", "PHE": "F", "PRO": "P",
    "SER": "S", "THR": "T", "TRP": "W", "TYR": "Y", "VAL": "V",
}


def pdb_chain_sequence(pdb_text, chain="A"):
    """Read a one-letter sequence for one chain from PDB text.

    Minimal CA-atom reader so the tool needs no structure library in the Lambda.
    One residue per CA record in the requested chain, in file order.
    """
    seq = []
    for line in pdb_text.splitlines():
        if not line.startswith("ATOM"):
            continue
        atom_name = line[12:16].strip()
        if atom_name != "CA":
            continue
        if line[21:22].strip() != chain:
            continue
        resname = line[17:20].strip().upper()
        seq.append(_THREE_TO_ONE.get(resname, "X"))
    return "".join(seq)


def ok(payload):
    """Wrap a successful tool result. Gateway reads the returned dict."""
    return payload


def error(message):
    """Wrap a tool error as a dict the agent can read and act on."""
    return {"error": str(message)}
