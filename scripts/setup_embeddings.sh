#!/usr/bin/env bash
set -euo pipefail

python3 -m pip install --no-cache-dir \
  "numpy<2" \
  "scikit-learn<1.5" \
  "pillow>=10.0.0" \
  "huggingface_hub==0.19.4" \
  "transformers==4.35.2" \
  "sentence-transformers==2.2.2"

PYTHONNOUSERSITE=1 python3 - <<'PY'
from sentence_transformers import SentenceTransformer
SentenceTransformer("intfloat/multilingual-e5-small")
print("Embedding model cached.")
PY
