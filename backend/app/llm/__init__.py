import os

# Never fetch litellm's cost map from GitHub at import time (slow/offline-hostile).
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
