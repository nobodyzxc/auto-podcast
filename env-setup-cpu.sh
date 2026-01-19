#!/usr/bin/env bash
set -euo pipefail

conda create -n podcast-whisper python=3.10 -y
conda run -n podcast-whisper pip install --no-cache-dir \
  torch==1.12.1+cpu torchvision==0.13.1+cpu torchaudio==0.12.1 \
  --extra-index-url https://download.pytorch.org/whl/cpu
conda run -n podcast-whisper pip install -U openai-whisper
