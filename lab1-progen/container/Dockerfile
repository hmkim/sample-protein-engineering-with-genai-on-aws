# ProGen2 protein sequence generation on AWS Batch (CPU).
# The immutable SageMaker PyTorch CPU image supplies Python 3.11 and torch 2.3.
FROM 763104351884.dkr.ecr.us-east-1.amazonaws.com/pytorch-inference:2.3-cpu-py311@sha256:fe40bbbcd795555beb25f4b93323ddee3a0b43b96bfd9ab1e0e396846468e4f6

COPY requirements.txt /tmp/requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/requirements.txt \
  && rm /tmp/requirements.txt

# Pin custom model code and weights to one reviewed Hugging Face commit. The
# Batch runtime loads only this local snapshot and cannot fetch another model.
ARG PROGEN_MODEL_ID=hugohrban/progen2-small
ARG PROGEN_REVISION=43237a0b733c6629226a079266d2985c9fdce9b7
RUN python -c "from huggingface_hub import snapshot_download; snapshot_download(repo_id='${PROGEN_MODEL_ID}', revision='${PROGEN_REVISION}', local_dir='/opt/models/progen2')"

COPY scripts/ /opt/progen/
RUN chmod +x /opt/progen/run_model.sh

ENV TMPDIR="/tmp" \
    PROGEN_MODEL_PATH="/opt/models/progen2" \
    HF_HUB_OFFLINE="1" \
    TRANSFORMERS_OFFLINE="1"
WORKDIR /opt/progen
ENTRYPOINT ["/opt/progen/run_model.sh"]
