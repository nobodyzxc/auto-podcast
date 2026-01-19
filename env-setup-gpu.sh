#!/usr/bin/env bash
set -euo pipefail

/opt/anaconda/bin/conda create -n podcast-whisper python=3.10 -y
/opt/anaconda/bin/conda run -n podcast-whisper pip install --no-cache-dir \
  torch==1.12.1+cu113 torchvision==0.13.1+cu113 torchaudio==0.12.1 \
  --extra-index-url https://download.pytorch.org/whl/cu113
/opt/anaconda/bin/conda run -n podcast-whisper pip install -U openai-whisper
