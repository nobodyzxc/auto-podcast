import torch
print("torch:", torch.__version__)
print("cuda version:", torch.version.cuda)
print("cuda avail:", torch.cuda.is_available())
print("device count:", torch.cuda.device_count())
