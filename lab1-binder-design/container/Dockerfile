# RFdiffusion + ProteinMPNN for binder design on AWS Batch (GPU).
# The RFdiffusion layer follows the upstream docker/Dockerfile recipe
# (CUDA 11.6, Python 3.9, torch 1.12.1+cu116, DGL 1.0.2, SE3Transformer).
# Code licenses: RFdiffusion BSD (University of Washington), ProteinMPNN MIT.
FROM nvcr.io/nvidia/cuda:11.6.2-cudnn8-runtime-ubuntu20.04

ARG DEBIAN_FRONTEND=noninteractive
RUN apt-get -q update \
  && apt-get install --no-install-recommends -y git wget ca-certificates python3.9 python3-pip \
  && python3.9 -m pip install -q -U --no-cache-dir pip \
  && rm -rf /var/lib/apt/lists/* \
  && apt-get autoremove -y \
  && apt-get clean

# RFdiffusion source and the two checkpoints binder design uses
# (Base_ckpt for unconditional, Complex_base_ckpt for binder/hotspot design).
RUN git clone --depth 1 https://github.com/RosettaCommons/RFdiffusion.git /app/RFdiffusion \
  && mkdir -p /app/RFdiffusion/models \
  && wget -q -P /app/RFdiffusion/models \
       http://files.ipd.uw.edu/pub/RFdiffusion/6f5902ac237024bdd0c176cb93063dc4/Base_ckpt.pt \
       http://files.ipd.uw.edu/pub/RFdiffusion/e29311f6f1bf1af907f9ef9f44b8328b/Complex_base_ckpt.pt

RUN python3.9 -m pip install -q --no-cache-dir \
      dgl==1.0.2+cu116 -f https://data.dgl.ai/wheels/cu116/repo.html \
      torch==1.12.1+cu116 --extra-index-url https://download.pytorch.org/whl/cu116 \
      e3nn==0.3.3 \
      wandb==0.12.0 \
      pynvml==11.0.0 \
      git+https://github.com/NVIDIA/dllogger#egg=dllogger \
      decorator==5.1.0 \
      hydra-core==1.3.2 \
      pyrsistent==0.19.3 \
      /app/RFdiffusion/env/SE3Transformer \
  && python3.9 -m pip install -q --no-cache-dir /app/RFdiffusion --no-deps

# ProteinMPNN (weights ship inside the repository) and the job helpers.
RUN git clone --depth 1 https://github.com/dauparas/ProteinMPNN.git /opt/ProteinMPNN

COPY requirements.txt /tmp/requirements.txt
RUN python3.9 -m pip install -q --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt

COPY scripts/ /opt/scripts/
RUN chmod +x /opt/scripts/run_design.sh

ENV DGLBACKEND="pytorch"
ENV TMPDIR="/tmp"
WORKDIR /app/RFdiffusion
ENTRYPOINT ["/opt/scripts/run_design.sh"]
