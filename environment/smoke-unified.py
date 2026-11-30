"""Runtime smoke checks; these do not substitute for checkpoint-based inference."""

import argparse
import importlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument("mode", choices=["models", "sim"])
args = p.parse_args()


if args.mode == "models":
    import numpy as np
    import torch
    from lerobot.policies.factory import get_policy_class
    from openwam.model.action_backbone.separate_action_dit import ActionSelfAttention

    assert torch.cuda.is_available(), "CUDA unavailable"
    with torch.inference_mode():
        model = ActionSelfAttention(64, 4, 16).cuda()
        output = model(torch.randn(1, 8, 64, device="cuda"))
        assert output.shape == (1, 8, 64) and torch.isfinite(output).all()
    from lerobot.policies.pi_gemma import PiGemmaForCausalLM
    from transformers import GemmaConfig

    config = GemmaConfig(
        vocab_size=128,
        hidden_size=64,
        intermediate_size=128,
        num_hidden_layers=1,
        num_attention_heads=4,
        num_key_value_heads=1,
        head_dim=16,
    )
    gemma = PiGemmaForCausalLM(config).cuda().eval()
    with torch.inference_mode():
        logits = gemma(input_ids=torch.tensor([[1, 2, 3]], device="cuda")).logits
        assert logits.shape == (1, 3, 128) and torch.isfinite(logits).all()
    pi05 = get_policy_class("pi05")
    print(
        json.dumps(
            {
                "python": sys.version,
                "torch": torch.__version__,
                "cuda": torch.version.cuda,
                "gpu": torch.cuda.get_device_name(),
                "numpy": np.__version__,
                "pi05_class": str(pi05),
                "pi_gemma_logits": list(logits.shape),
                "openwam_attention": list(output.shape),
                "checkpoint_inference": "not tested",
            },
            indent=2,
        )
    )
else:
    # Simulation uses its own supported runtime; model dependencies stay separate.
    os.environ.setdefault("OMNI_KIT_ACCEPT_EULA", "YES")
    rd = ROOT / "third_party/RoboDojo"
    sys.path[:0] = [str(ROOT), str(rd)]
    from robouse_rsi.config.benchmark_runtime import validate_runtime

    validate_runtime()
    from robouse_rsi.runtime.hosts.robodojo_imports import configure_imports

    configure_imports("sim")
    os.chdir(rd)
    import faulthandler

    faulthandler.dump_traceback_later(90, repeat=True)
    from env.camera_manager.capture.render_sync import zero_delay_kit_args
    from isaaclab.app import AppLauncher

    launcher = AppLauncher(
        headless=True,
        enable_cameras=True,
        device="cuda:0",
        kit_args=zero_delay_kit_args() + " --/app/hangDetector/enabled=false",
    )
    app = launcher.app
    exit_code = 0
    try:
        for name in [
            "env.environment.base_env",
            "env.robot_manager.robot_manager",
            "env.camera_manager.camera_manager",
            "env.scene_manager.scene_manager",
            "src.eval_client.eval_env",
        ]:
            importlib.import_module(name)
            print("IMPORT OK", name, flush=True)
        import isaaclab.sim as sim_utils
        from env.environment.base_env import BaseEnv
        from isaacsim.core.prims import SingleRigidPrim
        from omegaconf import OmegaConf

        class SmokeEnv(BaseEnv):
            env_spacing = 4.0

            def _setup_scene(self, sim):
                super()._setup_scene(sim)
                light = sim_utils.DomeLightCfg(intensity=1000.0)
                light.func("/World/Light", light)
                ground = sim_utils.CuboidCfg(
                    size=(10.0, 10.0, 0.1), collision_props=sim_utils.CollisionPropertiesCfg()
                )
                ground.func("/World/Ground", ground, translation=(0.0, 0.0, -0.05))
                cube = sim_utils.CuboidCfg(
                    size=(0.1, 0.1, 0.1),
                    rigid_props=sim_utils.RigidBodyPropertiesCfg(),
                    collision_props=sim_utils.CollisionPropertiesCfg(),
                    mass_props=sim_utils.MassPropertiesCfg(mass=1.0),
                )
                cube.func("/World/envs/env_0/SmokeCube", cube, translation=(0.0, 0.0, 0.5))

        cfg = OmegaConf.create(
            {
                "seed": 0,
                "device": "cuda:0",
                "use_fabric": True,
                "decimation": 1,
                "dt": 0.004,
                "render_interval": 10,
                "scene": {"num_envs": 1, "env_spacing": 4.0},
            }
        )
        env = SmokeEnv(cfg, app)
        try:
            env.reset(seed=0)
            import numpy as np
            from isaacsim.sensors.camera import Camera

            camera = Camera("/World/SmokeCamera", resolution=(64, 64))
            camera.set_world_pose(
                position=np.array([0.0, 0.0, 2.0]),
                orientation=np.array([1.0, 0.0, 0.0, 0.0]),
                camera_axes="usd",
            )
            camera.initialize()
            import carb.settings

            carb.settings.get_settings().set_bool("/isaaclab/render/rtx_sensors", True)
            body = SingleRigidPrim("/World/envs/env_0/SmokeCube")
            body.initialize()
            before = float(body.get_world_pose()[0][2])
            for _ in range(50):
                env.sim_step(render=True)
            after = float(body.get_world_pose()[0][2])
            assert after < before - 0.01, (before, after)
            rgb = camera.get_rgb()
            assert rgb.shape == (64, 64, 3) and np.isfinite(rgb).all() and rgb.max() > 0, rgb.shape
            print("CAMERA RGB OK", rgb.shape, flush=True)
            print(
                "ROBODOJO RESET/STEP/RENDER OK",
                {"cube_z_before": before, "cube_z_after": after},
                flush=True,
            )
        finally:
            env.close()
        print("No trained policy or benchmark score was tested.", flush=True)
    except BaseException:
        exit_code = 1
        import traceback

        traceback.print_exc()
        sys.stderr.flush()
        raise
    finally:
        app.close(skip_cleanup=False)
