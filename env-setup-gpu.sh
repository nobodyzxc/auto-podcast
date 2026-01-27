#!/usr/bin/env bash
set -euo pipefail

conda create -n podcast-whisper python=3.10 -y
conda run -n podcast-whisper pip install --no-cache-dir \
  torch==2.3.1 torchvision==0.18.1 torchaudio==2.3.1 \
  --index-url https://download.pytorch.org/whl/cu121
conda run -n podcast-whisper pip install -U openai-whisper
