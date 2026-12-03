import json
import logging
import os

import torch
from transformers import EsmForMaskedLM, EsmTokenizer

logging.basicConfig(level=logging.INFO)

# SaProt 650M, structure-aware protein language model (MIT license). SaProt uses
# the ESM architecture with a structure-aware vocabulary, so it loads with the
# standard EsmTokenizer and EsmForMaskedLM classes. The input sequence is a
# structure-aware (SA) sequence: each residue is an amino acid letter followed by
# a lowercase Foldseek 3Di letter, e.g. "M#EvVpQp" where "#" marks a residue with
# no structure token.
DEFAULT_MODEL_ID = "westlake-repl/SaProt_650M_AF2"


def model_fn(model_dir):
    model_id = os.getenv("PLM_MODEL_ID", DEFAULT_MODEL_ID)
    logging.info("model_fn: loading %s", model_id)

    tokenizer = EsmTokenizer.from_pretrained(model_id)
    model = EsmForMaskedLM.from_pretrained(model_id)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = model.to(device)
    model.eval()
    logging.info("model_fn: model ready on %s", device)
    return model, tokenizer, device


def input_fn(request_body, content_type="application/json"):
    if content_type != "application/json":
        raise ValueError(f"Unsupported content type: {content_type}")
    data = json.loads(request_body)
    sequence = data["sequence"]
    mode = data.get("mode", "embeddings")
    return sequence, mode


def predict_fn(input_data, model_artifacts):
    sequence, mode = input_data
    model, tokenizer, device = model_artifacts
    if mode != "embeddings":
        raise ValueError(f"Unsupported mode: {mode}")

    inputs = tokenizer(sequence, return_tensors="pt").to(device)
    with torch.no_grad():
        output = model(**inputs, output_hidden_states=True)

    # Last hidden state, shape [1, L, H]. Mean-pool over residue tokens and
    # drop the first (BOS/CLS) and last (EOS) positions.
    last_hidden = output.hidden_states[-1]
    pooled = last_hidden[:, 1:-1, :].mean(dim=1)
    return pooled


def output_fn(prediction, accept="application/json"):
    if accept != "application/json":
        raise ValueError(f"Unsupported accept type: {accept}")
    embeddings = prediction.detach().cpu().numpy().tolist()
    return json.dumps({"embeddings": embeddings}), accept
