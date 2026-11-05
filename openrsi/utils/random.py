"""Shared seed everywhere implementation."""

import os
import random

import numpy as np


def seed_everywhere(seed: int) -> None:
    """Mirror ``cosmos_policy.utils.utils.set_seed_everywhere`` locally."""
    np.random.seed(seed)
    random.seed(seed)
    os.environ["PYTHONHASHSEED"] = str(seed)
    try:
        import torch
    except ImportError:
        return
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
