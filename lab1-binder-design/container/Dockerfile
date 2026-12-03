# RFdiffusion + ProteinMPNN for binder design on AWS Batch (GPU).
# Base: the official Rosetta Commons RFdiffusion image (CUDA 11.6, Python 3.9 in
# /app/RFdiffusion/.venv with torch 1.12.1, DGL and SE3Transformer installed).
# The upstream pip recipe is not reproducible any more because the DGL CUDA
# wheel host (data.dgl.ai) no longer answers, so the published image is the
# reliable starting point. Code licenses: RFdiffusion BSD, ProteinMPNN MIT.
FROM rosettacommons/rfdiffusion:latest

ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get -q update \
  && apt-get install --no-install-recommends -y git wget curl unzip ca-certificates \
  && rm -rf /var/lib/apt/lists/* \
  && apt-get clean

# AWS CLI v2 (the image's venv has no pip, so use the official installer).
RUN curl -sSL "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o /tmp/awscliv2.zip \
  && unzip -q /tmp/awscliv2.zip -d /tmp \
  && /tmp/aws/install \
  && rm -rf /tmp/aws /tmp/awscliv2.zip

# Checkpoints used for binder design: Base_ckpt (unconditional) and
# Complex_base_ckpt (hotspot-conditioned binder design). About 1.5 GB.
RUN mkdir -p /app/RFdiffusion/models \
  && wget -q -P /app/RFdiffusion/models \
       http://files.ipd.uw.edu/pub/RFdiffusion/6f5902ac237024bdd0c176cb93063dc4/Base_ckpt.pt \
       http://files.ipd.uw.edu/pub/RFdiffusion/e29311f6f1bf1af907f9ef9f44b8328b/Complex_base_ckpt.pt

# ProteinMPNN (weights ship inside the repository). It needs only torch and
# numpy, both already present in the RFdiffusion environment.
RUN git clone --depth 1 https://github.com/dauparas/ProteinMPNN.git /opt/ProteinMPNN

COPY scripts/ /opt/scripts/
RUN chmod +x /opt/scripts/run_design.sh /opt/scripts/mpnn_prep.py

ENV DGLBACKEND="pytorch"
ENV TMPDIR="/tmp"
WORKDIR /app/RFdiffusion
ENTRYPOINT ["/opt/scripts/run_design.sh"]
