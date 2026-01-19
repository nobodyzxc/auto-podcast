#!/usr/bin/env bash
set -euo pipefail

conda create -n podcast-whisper python=3.10 -y
conda activate podcast-whisper
conda install -y -c pytorch pytorch torchvision torchaudio cpuonly
pip install -U openai-whisper
