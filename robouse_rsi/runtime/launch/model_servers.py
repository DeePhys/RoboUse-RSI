"""Native policy initialization and warmup for vendor-specific transports."""

import logging
import time

from robouse_rsi.integrations.models.loading import load_model
from robouse_rsi.integrations.models.servers import pi05, robotwin

log = logging.getLogger(__name__)


def run_pi05(args):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    policy = load_model(
        "pi05", {"weights": str(args.checkpoint), "device": args.device}, benchmark="robocasa"
    )
    try:
        pi05.serve(policy, host=args.host, port=args.port)
    finally:
        policy.close()


def run_robotwin(args):
    import numpy as np

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s", force=True
    )
    policy = load_model("robotwin_pi05", vars(args), benchmark="robotwin")
    try:
        if not args.no_warmup:
            started = time.monotonic()
            dummy = {
                "input_rgb_arr": [np.zeros((240, 320, 3), np.uint8)] * 3,
                "input_state": np.zeros(14, np.float32),
                "instruction": "warmup",
                "reset": True,
            }
            actions = policy.infer(dummy)["actions"]
            policy.reset()
            log.info("warmup ok: actions %s in %.1fs", actions.shape, time.monotonic() - started)
        robotwin.serve(
            policy,
            host=args.host,
            port=args.port,
            metadata={
                "family": "robotwin",
                "train_config": args.train_config,
                "model_name": args.model_name,
                "checkpoint_id": str(args.checkpoint_id),
                "pi0_step": args.pi0_step,
                "prompt_prefix": policy._prefix,
            },
        )
    finally:
        policy.close()
