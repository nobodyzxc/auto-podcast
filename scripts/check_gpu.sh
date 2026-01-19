#!/usr/bin/env bash
set -euo pipefail

env_name="${1:-podcast-whisper}"
stub_so="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/libittnotify_stub.so"

if command -v nvidia-smi >/dev/null 2>&1; then
  echo "== nvidia-smi =="
  nvidia-smi
else
  echo "nvidia-smi not found"
fi

echo "== torch check ($env_name) =="
if [[ -f "$stub_so" ]]; then
  LD_PRELOAD="$stub_so" /opt/anaconda/bin/conda run -n "$env_name" python3 - <<'PY'
import torch
print("torch:", torch.__version__)
print("cuda version:", torch.version.cuda)
print("cuda avail:", torch.cuda.is_available())
print("device count:", torch.cuda.device_count())
PY
else
  /opt/anaconda/bin/conda run -n "$env_name" python3 - <<'PY'
import torch
print("torch:", torch.__version__)
print("cuda version:", torch.version.cuda)
print("cuda avail:", torch.cuda.is_available())
print("device count:", torch.cuda.device_count())
PY
fi
