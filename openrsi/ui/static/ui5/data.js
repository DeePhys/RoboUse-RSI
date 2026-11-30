// Generated directly from OpenRSI-UI4-20261124 real recording
// Framework role mapping follows openrsi/ui/static/framework.js
(() => {
  const run = {
    "id": "fold-clothes-roboicl-s0-l0",
    "title": "roboicl-ui-live-s0-l0",
    "shortName": "Fold clothes",
    "benchmark": "RoboDojo",
    "method": "RoboICL",
    "taskKey": "fold_clothes",
    "taskName": "Fold clothes",
    "zhTask": "叠衣服（RoboICL 实时录制 · seed 0 · layout 0 · anchor210 · 60 步）",
    "task": "Fold the clothes neatly on the table using dual arms (RoboICL live recording, anchor210, 60 control steps).",
    "identifier": "20261123-141247-s0 · seed 0 · layout 0 · anchor210",
    "started": "2026-11-23 14:12:47",
    "status": "Completed",
    "outcome": {
      "label": "Failed · score 0.0",
      "tone": "bad"
    },
    "maxStep": 59,
    "reportedSteps": 60,
    "frameDir": "frames/fold_clothes",
    "frameExt": "jpg",
    "frameSteps": [],
    "video": null,
    "videoNote": "Left wrist, Head, Right wrist · 来自 OpenRSI-UI4-20261124 真实三路相机视频。",
    "roles": {
      "orchestration": {
        "state": "active",
        "note": "Policy service lifecycle & decision boundary: episode.started, reset, get_action (6 rounds), finalize."
      },
      "execution": {
        "state": "active",
        "note": "Action-generating LLM calls (gpt-6-astra × 6), action batch preparation (decisions), and RoboDojo simulator execution (60 steps)."
      },
      "evaluation": {
        "state": "active",
        "note": "Native RoboDojo evaluator verdict (result.received: success=false, score=0.0)."
      },
      "context": {
        "state": "active",
        "note": "Multi-camera image budget (anchor210) and observation history updates (update_obs)."
      },
      "learning": {
        "state": "disabled",
        "note": "No learning or knowledge-update records in this 0-shot RoboICL run."
      }
    },
    "events": [{
      "seq": 1,
      "lane": "role",
      "role": "orchestration",
      "stage": "Initialize workflow",
      "step": 0,
      "time": "14:12:47",
      "op": "episode.started",
      "reported": true,
      "title": "Episode started · Fold clothes",
      "input": {
        "summary": "Initialize RoboDojo fold_clothes episode_000 (seed 0, layout 0)",
        "to": "OpenRSI Runtime",
        "fields": {
          "benchmark": "RoboDojo",
          "task": "fold_clothes",
          "method": "RoboICL",
          "variant": "anchor210",
          "seed": 0
        }
      },
      "output": {
        "summary": "Episode lifecycle started",
        "from": "OpenRSI Runtime"
      },
      "id": "fold-clothes-0",
      "index": 0
    }, {
      "seq": 2,
      "lane": "role",
      "role": "context",
      "stage": "Assemble model context",
      "step": 0,
      "time": "14:12:47",
      "op": "image_budget",
      "reported": true,
      "title": "Context image budget · anchor210",
      "input": {
        "summary": "Configure multi-camera observation retention & anchor frames",
        "to": "ContextManager"
      },
      "output": {
        "summary": "step=0 · image_budget configured",
        "from": "ContextManager",
        "fields": {
          "phase": "manifest_admission",
          "train_images": 24,
          "live_max_images": 24,
          "max_total_images": 48,
          "image_limit": 50
        }
      },
      "id": "fold-clothes-1",
      "index": 1
    }, {
      "seq": 3,
      "lane": "policy",
      "role": "orchestration",
      "stage": "Initialize policy session",
      "step": 0,
      "time": "14:13:23",
      "op": "reset",
      "duration": 0.002,
      "agentRole": "PolicyService",
      "reported": true,
      "title": "Initialize policy session (reset)",
      "input": {
        "summary": "Reset RoboICL policy service state for fold_clothes",
        "to": "PolicyService"
      },
      "output": {
        "summary": "Policy session ready (0.002s)",
        "from": "PolicyService"
      },
      "id": "fold-clothes-2",
      "index": 2
    }, {
      "seq": 7,
      "lane": "role",
      "role": "context",
      "stage": "Update observation history",
      "step": 0,
      "time": "14:13:23",
      "op": "update_obs",
      "duration": 0.955,
      "reported": true,
      "title": "Update observation history · step 0",
      "input": {
        "summary": "3-camera RGB (left_wrist, head, right_wrist) + 14-DoF robot state at step 0",
        "to": "ContextMemory",
        "fields": {
          "step": 0,
          "cameras": 3,
          "state_dims": 14
        }
      },
      "output": {
        "summary": "Observation buffered into policy context (0.955s)",
        "from": "ContextMemory"
      },
      "id": "fold-clothes-3",
      "index": 3
    }, {
      "seq": 14,
      "lane": "policy",
      "role": "orchestration",
      "stage": "Request / receive policy actions",
      "step": 0,
      "time": "14:13:24",
      "op": "get_action",
      "duration": 83.2,
      "agentRole": "PolicyService",
      "reported": true,
      "title": "Request policy actions · round 1 (step 0)",
      "input": {
        "summary": "Policy service boundary: request 10-step action batch at step 0",
        "to": "RoboICL PolicyService",
        "fields": {
          "round": 1,
          "step": 0,
          "horizon": 10
        }
      },
      "output": {
        "summary": "Returned 10-step action batch after 83.2s",
        "from": "RoboICL PolicyService",
        "fields": {
          "duration_s": 83.2,
          "status": "completed"
        }
      },
      "id": "fold-clothes-4",
      "index": 4
    }, {
      "seq": 19,
      "lane": "llm",
      "role": "execution",
      "stage": "Generate actions / control code",
      "step": 0,
      "time": "14:13:25",
      "op": "act",
      "reported": true,
      "agentRole": "ActionModel",
      "model": "gpt-6-astra",
      "duration": 82.4,
      "tokens": {
        "input": 72726,
        "output": 2169,
        "reasoning": 1699,
        "cached": 0
      },
      "title": "LLM generate · round 1 (act)",
      "input": {
        "summary": "You are the decision policy for a simulated robot benchmark. Do not use shell, web, file tools, or delegate. All required observations are attached. Follow the robot task and action contract in the context below. Images are attached in attachment_index order; match each to its po…",
        "to": "gpt-6-astra",
        "fields": {
          "round": 1,
          "step": 0,
          "input_tokens": 72726,
          "cached_tokens": 0
        }
      },
      "output": {
        "summary": "function_call: act · 10×14 action rows",
        "from": "gpt-6-astra",
        "note": "Begin an open-gripper approach toward the left cuff, adjusting inward for the current shirt placement while keeping the right arm stationary.",
        "rows": [
          [
            0.0001,
            0.0001,
            0.0003,
            -0.006,
            0.002,
            0,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0004,
            0.0004,
            0.0016,
            -0.032,
            0.01,
            -0.002,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0008,
            0.0008,
            0.003,
            -0.059,
            0.019,
            -0.004,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0013,
            0.0013,
            0.0042,
            -0.081,
            0.027,
            -0.008,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0018,
            0.002,
            0.0051,
            -0.099,
            0.034,
            -0.012,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0025,
            0.0027,
            0.0057,
            -0.113,
            0.04,
            -0.016,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0031,
            0.0035,
            0.0062,
            -0.123,
            0.044,
            -0.022,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0038,
            0.0044,
            0.0064,
            -0.129,
            0.046,
            -0.027,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0044,
            0.0053,
            0.0063,
            -0.131,
            0.047,
            -0.032,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0048,
            0.006,
            0.006,
            -0.13,
            0.046,
            -0.036,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ]
        ],
        "fields": {
          "output_tokens": 2169,
          "reasoning_tokens": 1699,
          "duration_s": 82.4
        }
      },
      "id": "fold-clothes-5",
      "index": 5
    }, {
      "seq": 27,
      "lane": "role",
      "role": "execution",
      "stage": "Prepare action batch",
      "step": 0,
      "time": "14:14:47",
      "op": "decisions",
      "reported": true,
      "title": "Prepare action batch · round 1 (step 0)",
      "input": {
        "summary": "Convert LLM tool call into 10×14 controller deltas",
        "to": "ActionDispatcher",
        "fields": {
          "step": 0,
          "rows": 10
        }
      },
      "output": {
        "summary": "Begin an open-gripper approach toward the left cuff, adjusting inward for the current shirt placement while keeping the ",
        "from": "ActionDispatcher",
        "note": "Begin an open-gripper approach toward the left cuff, adjusting inward for the current shirt placement while keeping the right arm stationary.",
        "rows": [
          [
            0.0001,
            0.0001,
            0.0003,
            -0.006,
            0.002,
            0,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0004,
            0.0004,
            0.0016,
            -0.032,
            0.01,
            -0.002,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0008,
            0.0008,
            0.003,
            -0.059,
            0.019,
            -0.004,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0013,
            0.0013,
            0.0042,
            -0.081,
            0.027,
            -0.008,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0018,
            0.002,
            0.0051,
            -0.099,
            0.034,
            -0.012,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0025,
            0.0027,
            0.0057,
            -0.113,
            0.04,
            -0.016,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0031,
            0.0035,
            0.0062,
            -0.123,
            0.044,
            -0.022,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0038,
            0.0044,
            0.0064,
            -0.129,
            0.046,
            -0.027,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0044,
            0.0053,
            0.0063,
            -0.131,
            0.047,
            -0.032,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0048,
            0.006,
            0.006,
            -0.13,
            0.046,
            -0.036,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ]
        ]
      },
      "id": "fold-clothes-6",
      "index": 6
    }, {
      "seq": 112,
      "lane": "role",
      "role": "execution",
      "stage": "Execute in environment",
      "step": 9,
      "time": "14:14:54",
      "op": "execute_batch",
      "reported": true,
      "duration": 1.22,
      "title": "Execute in environment · steps 0→10",
      "input": {
        "summary": "Dispatch 10 control steps to RoboDojo simulator",
        "to": "RoboDojo Simulator"
      },
      "output": {
        "summary": "Executed 10 steps (0→10) in 1.22s",
        "from": "RoboDojo Simulator",
        "fields": {
          "executed_steps": 10,
          "step_interval": "[0, 10]",
          "sim_time_s": 1.22
        }
      },
      "id": "fold-clothes-7",
      "index": 7
    }, {
      "seq": 116,
      "lane": "role",
      "role": "context",
      "stage": "Update observation history",
      "step": 10,
      "time": "14:14:54",
      "op": "update_obs",
      "duration": 0.271,
      "reported": true,
      "title": "Update observation history · step 10",
      "input": {
        "summary": "3-camera RGB (left_wrist, head, right_wrist) + 14-DoF robot state at step 10",
        "to": "ContextMemory",
        "fields": {
          "step": 10,
          "cameras": 3,
          "state_dims": 14
        }
      },
      "output": {
        "summary": "Observation buffered into policy context (0.271s)",
        "from": "ContextMemory"
      },
      "id": "fold-clothes-8",
      "index": 8
    }, {
      "seq": 121,
      "lane": "policy",
      "role": "orchestration",
      "stage": "Request / receive policy actions",
      "step": 10,
      "time": "14:14:54",
      "op": "get_action",
      "duration": 157.0,
      "agentRole": "PolicyService",
      "reported": true,
      "title": "Request policy actions · round 2 (step 10)",
      "input": {
        "summary": "Policy service boundary: request 10-step action batch at step 10",
        "to": "RoboICL PolicyService",
        "fields": {
          "round": 2,
          "step": 10,
          "horizon": 10
        }
      },
      "output": {
        "summary": "Returned 10-step action batch after 157.0s",
        "from": "RoboICL PolicyService",
        "fields": {
          "duration_s": 157.0,
          "status": "completed"
        }
      },
      "id": "fold-clothes-9",
      "index": 9
    }, {
      "seq": 126,
      "lane": "llm",
      "role": "execution",
      "stage": "Generate actions / control code",
      "step": 10,
      "time": "14:14:55",
      "op": "act",
      "reported": true,
      "agentRole": "ActionModel",
      "model": "gpt-6-astra",
      "duration": 156.5,
      "tokens": {
        "input": 75306,
        "output": 4018,
        "reasoning": 3499,
        "cached": 0
      },
      "title": "LLM generate · round 2 (act)",
      "input": {
        "summary": "You are the decision policy for a simulated robot benchmark. Do not use shell, web, file tools, or delegate. All required observations are attached. Follow the robot task and action contract in the context below. Images are attached in attachment_index order; match each to its po…",
        "to": "gpt-6-astra",
        "fields": {
          "round": 2,
          "step": 10,
          "input_tokens": 75306,
          "cached_tokens": 0
        }
      },
      "output": {
        "summary": "function_call: act · 10×14 action rows",
        "from": "gpt-6-astra",
        "note": "Continue aligning the left gripper downward above the current left cuff, slowing near the estimated approach pose. Keep the right arm stationary; cuff alignment needs visual confirmation before descent.",
        "rows": [
          [
            0.0038,
            0.0068,
            0.0048,
            -0.11232,
            0.01926,
            -0.04014,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0036,
            0.0065,
            0.0043,
            -0.10296,
            0.017655,
            -0.036795,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0033,
            0.006,
            0.0037,
            -0.0936,
            0.01605,
            -0.03345,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.003,
            0.0053,
            0.0031,
            -0.08112,
            0.01391,
            -0.02899,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0026,
            0.0046,
            0.0025,
            -0.06864,
            0.01177,
            -0.02453,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0022,
            0.0038,
            0.0019,
            -0.05616,
            0.00963,
            -0.02007,
            0.95,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0017,
            0.003,
            0.0013,
            -0.04368,
            0.00749,
            -0.01561,
            0.9,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0012,
            0.0021,
            0.0007,
            -0.0312,
            0.00535,
            -0.01115,
            0.85,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0006,
            0.0012,
            0.0002,
            -0.02184,
            0.003745,
            -0.007805,
            0.8,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0002,
            0.0005,
            0,
            -0.01248,
            0.00214,
            -0.00446,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ]
        ],
        "fields": {
          "output_tokens": 4018,
          "reasoning_tokens": 3499,
          "duration_s": 156.5
        }
      },
      "id": "fold-clothes-10",
      "index": 10
    }, {
      "seq": 134,
      "lane": "role",
      "role": "execution",
      "stage": "Prepare action batch",
      "step": 10,
      "time": "14:17:31",
      "op": "decisions",
      "reported": true,
      "title": "Prepare action batch · round 2 (step 10)",
      "input": {
        "summary": "Convert LLM tool call into 10×14 controller deltas",
        "to": "ActionDispatcher",
        "fields": {
          "step": 10,
          "rows": 10
        }
      },
      "output": {
        "summary": "Continue aligning the left gripper downward above the current left cuff, slowing near the estimated approach pose. Keep ",
        "from": "ActionDispatcher",
        "note": "Continue aligning the left gripper downward above the current left cuff, slowing near the estimated approach pose. Keep the right arm stationary; cuff alignment needs visual confirmation before descent.",
        "rows": [
          [
            0.0038,
            0.0068,
            0.0048,
            -0.11232,
            0.01926,
            -0.04014,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0036,
            0.0065,
            0.0043,
            -0.10296,
            0.017655,
            -0.036795,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0033,
            0.006,
            0.0037,
            -0.0936,
            0.01605,
            -0.03345,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.003,
            0.0053,
            0.0031,
            -0.08112,
            0.01391,
            -0.02899,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0026,
            0.0046,
            0.0025,
            -0.06864,
            0.01177,
            -0.02453,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0022,
            0.0038,
            0.0019,
            -0.05616,
            0.00963,
            -0.02007,
            0.95,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0017,
            0.003,
            0.0013,
            -0.04368,
            0.00749,
            -0.01561,
            0.9,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0012,
            0.0021,
            0.0007,
            -0.0312,
            0.00535,
            -0.01115,
            0.85,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0006,
            0.0012,
            0.0002,
            -0.02184,
            0.003745,
            -0.007805,
            0.8,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.0002,
            0.0005,
            0,
            -0.01248,
            0.00214,
            -0.00446,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ]
        ]
      },
      "id": "fold-clothes-11",
      "index": 11
    }, {
      "seq": 219,
      "lane": "role",
      "role": "execution",
      "stage": "Execute in environment",
      "step": 19,
      "time": "14:17:38",
      "op": "execute_batch",
      "reported": true,
      "duration": 0.82,
      "title": "Execute in environment · steps 10→20",
      "input": {
        "summary": "Dispatch 10 control steps to RoboDojo simulator",
        "to": "RoboDojo Simulator"
      },
      "output": {
        "summary": "Executed 10 steps (10→20) in 0.82s",
        "from": "RoboDojo Simulator",
        "fields": {
          "executed_steps": 10,
          "step_interval": "[10, 20]",
          "sim_time_s": 0.82
        }
      },
      "id": "fold-clothes-12",
      "index": 12
    }, {
      "seq": 223,
      "lane": "role",
      "role": "context",
      "stage": "Update observation history",
      "step": 20,
      "time": "14:17:38",
      "op": "update_obs",
      "duration": 0.262,
      "reported": true,
      "title": "Update observation history · step 20",
      "input": {
        "summary": "3-camera RGB (left_wrist, head, right_wrist) + 14-DoF robot state at step 20",
        "to": "ContextMemory",
        "fields": {
          "step": 20,
          "cameras": 3,
          "state_dims": 14
        }
      },
      "output": {
        "summary": "Observation buffered into policy context (0.262s)",
        "from": "ContextMemory"
      },
      "id": "fold-clothes-13",
      "index": 13
    }, {
      "seq": 228,
      "lane": "policy",
      "role": "orchestration",
      "stage": "Request / receive policy actions",
      "step": 20,
      "time": "14:17:38",
      "op": "get_action",
      "duration": 117.1,
      "agentRole": "PolicyService",
      "reported": true,
      "title": "Request policy actions · round 3 (step 20)",
      "input": {
        "summary": "Policy service boundary: request 10-step action batch at step 20",
        "to": "RoboICL PolicyService",
        "fields": {
          "round": 3,
          "step": 20,
          "horizon": 10
        }
      },
      "output": {
        "summary": "Returned 10-step action batch after 117.1s",
        "from": "RoboICL PolicyService",
        "fields": {
          "duration_s": 117.1,
          "status": "completed"
        }
      },
      "id": "fold-clothes-14",
      "index": 14
    }, {
      "seq": 233,
      "lane": "llm",
      "role": "execution",
      "stage": "Generate actions / control code",
      "step": 20,
      "time": "14:17:38",
      "op": "act",
      "reported": true,
      "agentRole": "ActionModel",
      "model": "gpt-6-astra",
      "duration": 116.6,
      "tokens": {
        "input": 77935,
        "output": 2840,
        "reasoning": 2432,
        "cached": 12288
      },
      "title": "LLM generate · round 3 (act)",
      "input": {
        "summary": "You are the decision policy for a simulated robot benchmark. Do not use shell, web, file tools, or delegate. All required observations are attached. Follow the robot task and action contract in the context below. Images are attached in attachment_index order; match each to its po…",
        "to": "gpt-6-astra",
        "fields": {
          "round": 3,
          "step": 20,
          "input_tokens": 77935,
          "cached_tokens": 12288
        }
      },
      "output": {
        "summary": "function_call: act · 10×14 action rows",
        "from": "gpt-6-astra",
        "note": "Adjust toward the left cuff center and descend with the gripper partially open. Keep the right arm stationary; reassess alignment before closing.",
        "rows": [
          [
            0.002,
            -0.0015,
            -0.002,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.002,
            -0.0015,
            -0.004,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.002,
            -0.0015,
            -0.006,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.002,
            -0.0015,
            -0.008,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.002,
            -0.0015,
            -0.01,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.002,
            -0.0015,
            -0.01,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.001,
            -0.0005,
            -0.01,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.001,
            -0.0005,
            -0.008,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            -0.005,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            -0.001,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ]
        ],
        "fields": {
          "output_tokens": 2840,
          "reasoning_tokens": 2432,
          "duration_s": 116.6
        }
      },
      "id": "fold-clothes-15",
      "index": 15
    }, {
      "seq": 241,
      "lane": "role",
      "role": "execution",
      "stage": "Prepare action batch",
      "step": 20,
      "time": "14:19:35",
      "op": "decisions",
      "reported": true,
      "title": "Prepare action batch · round 3 (step 20)",
      "input": {
        "summary": "Convert LLM tool call into 10×14 controller deltas",
        "to": "ActionDispatcher",
        "fields": {
          "step": 20,
          "rows": 10
        }
      },
      "output": {
        "summary": "Adjust toward the left cuff center and descend with the gripper partially open. Keep the right arm stationary; reassess ",
        "from": "ActionDispatcher",
        "note": "Adjust toward the left cuff center and descend with the gripper partially open. Keep the right arm stationary; reassess alignment before closing.",
        "rows": [
          [
            0.002,
            -0.0015,
            -0.002,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.002,
            -0.0015,
            -0.004,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.002,
            -0.0015,
            -0.006,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.002,
            -0.0015,
            -0.008,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.002,
            -0.0015,
            -0.01,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.002,
            -0.0015,
            -0.01,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.001,
            -0.0005,
            -0.01,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.001,
            -0.0005,
            -0.008,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            -0.005,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            -0.001,
            0,
            0,
            0,
            0.75,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ]
        ]
      },
      "id": "fold-clothes-16",
      "index": 16
    }, {
      "seq": 326,
      "lane": "role",
      "role": "execution",
      "stage": "Execute in environment",
      "step": 29,
      "time": "14:19:41",
      "op": "execute_batch",
      "reported": true,
      "duration": 0.83,
      "title": "Execute in environment · steps 20→30",
      "input": {
        "summary": "Dispatch 10 control steps to RoboDojo simulator",
        "to": "RoboDojo Simulator"
      },
      "output": {
        "summary": "Executed 10 steps (20→30) in 0.83s",
        "from": "RoboDojo Simulator",
        "fields": {
          "executed_steps": 10,
          "step_interval": "[20, 30]",
          "sim_time_s": 0.83
        }
      },
      "id": "fold-clothes-17",
      "index": 17
    }, {
      "seq": 330,
      "lane": "role",
      "role": "context",
      "stage": "Update observation history",
      "step": 30,
      "time": "14:19:42",
      "op": "update_obs",
      "duration": 0.266,
      "reported": true,
      "title": "Update observation history · step 30",
      "input": {
        "summary": "3-camera RGB (left_wrist, head, right_wrist) + 14-DoF robot state at step 30",
        "to": "ContextMemory",
        "fields": {
          "step": 30,
          "cameras": 3,
          "state_dims": 14
        }
      },
      "output": {
        "summary": "Observation buffered into policy context (0.266s)",
        "from": "ContextMemory"
      },
      "id": "fold-clothes-18",
      "index": 18
    }, {
      "seq": 335,
      "lane": "policy",
      "role": "orchestration",
      "stage": "Request / receive policy actions",
      "step": 30,
      "time": "14:19:42",
      "op": "get_action",
      "duration": 36.0,
      "agentRole": "PolicyService",
      "reported": true,
      "title": "Request policy actions · round 4 (step 30)",
      "input": {
        "summary": "Policy service boundary: request 10-step action batch at step 30",
        "to": "RoboICL PolicyService",
        "fields": {
          "round": 4,
          "step": 30,
          "horizon": 10
        }
      },
      "output": {
        "summary": "Returned 10-step action batch after 36.0s",
        "from": "RoboICL PolicyService",
        "fields": {
          "duration_s": 36.0,
          "status": "completed"
        }
      },
      "id": "fold-clothes-19",
      "index": 19
    }, {
      "seq": 340,
      "lane": "llm",
      "role": "execution",
      "stage": "Generate actions / control code",
      "step": 30,
      "time": "14:19:42",
      "op": "act",
      "reported": true,
      "agentRole": "ActionModel",
      "model": "gpt-6-astra",
      "duration": 35.5,
      "tokens": {
        "input": 80508,
        "output": 859,
        "reasoning": 516,
        "cached": 0
      },
      "title": "LLM generate · round 4 (act)",
      "input": {
        "summary": "You are the decision policy for a simulated robot benchmark. Do not use shell, web, file tools, or delegate. All required observations are attached. Follow the robot task and action contract in the context below. Images are attached in attachment_index order; match each to its po…",
        "to": "gpt-6-astra",
        "fields": {
          "round": 4,
          "step": 30,
          "input_tokens": 80508,
          "cached_tokens": 0
        }
      },
      "output": {
        "summary": "function_call: act · 10×14 action rows",
        "from": "gpt-6-astra",
        "note": "Close the left gripper around the visually aligned cuff, then lift slightly to check retention. Keep the right arm stationary.",
        "rows": [
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.65,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.55,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.45,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.35,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.25,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.15,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.05,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0.004,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0.007,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ]
        ],
        "fields": {
          "output_tokens": 859,
          "reasoning_tokens": 516,
          "duration_s": 35.5
        }
      },
      "id": "fold-clothes-20",
      "index": 20
    }, {
      "seq": 348,
      "lane": "role",
      "role": "execution",
      "stage": "Prepare action batch",
      "step": 30,
      "time": "14:20:18",
      "op": "decisions",
      "reported": true,
      "title": "Prepare action batch · round 4 (step 30)",
      "input": {
        "summary": "Convert LLM tool call into 10×14 controller deltas",
        "to": "ActionDispatcher",
        "fields": {
          "step": 30,
          "rows": 10
        }
      },
      "output": {
        "summary": "Close the left gripper around the visually aligned cuff, then lift slightly to check retention. Keep the right arm stati",
        "from": "ActionDispatcher",
        "note": "Close the left gripper around the visually aligned cuff, then lift slightly to check retention. Keep the right arm stationary.",
        "rows": [
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.65,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.55,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.45,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.35,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.25,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.15,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0.05,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0.004,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0.007,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ]
        ]
      },
      "id": "fold-clothes-21",
      "index": 21
    }, {
      "seq": 433,
      "lane": "role",
      "role": "execution",
      "stage": "Execute in environment",
      "step": 39,
      "time": "14:20:24",
      "op": "execute_batch",
      "reported": true,
      "duration": 0.86,
      "title": "Execute in environment · steps 30→40",
      "input": {
        "summary": "Dispatch 10 control steps to RoboDojo simulator",
        "to": "RoboDojo Simulator"
      },
      "output": {
        "summary": "Executed 10 steps (30→40) in 0.86s",
        "from": "RoboDojo Simulator",
        "fields": {
          "executed_steps": 10,
          "step_interval": "[30, 40]",
          "sim_time_s": 0.86
        }
      },
      "id": "fold-clothes-22",
      "index": 22
    }, {
      "seq": 437,
      "lane": "role",
      "role": "context",
      "stage": "Update observation history",
      "step": 40,
      "time": "14:20:25",
      "op": "update_obs",
      "duration": 0.264,
      "reported": true,
      "title": "Update observation history · step 40",
      "input": {
        "summary": "3-camera RGB (left_wrist, head, right_wrist) + 14-DoF robot state at step 40",
        "to": "ContextMemory",
        "fields": {
          "step": 40,
          "cameras": 3,
          "state_dims": 14
        }
      },
      "output": {
        "summary": "Observation buffered into policy context (0.264s)",
        "from": "ContextMemory"
      },
      "id": "fold-clothes-23",
      "index": 23
    }, {
      "seq": 442,
      "lane": "policy",
      "role": "orchestration",
      "stage": "Request / receive policy actions",
      "step": 40,
      "time": "14:20:25",
      "op": "get_action",
      "duration": 62.9,
      "agentRole": "PolicyService",
      "reported": true,
      "title": "Request policy actions · round 5 (step 40)",
      "input": {
        "summary": "Policy service boundary: request 10-step action batch at step 40",
        "to": "RoboICL PolicyService",
        "fields": {
          "round": 5,
          "step": 40,
          "horizon": 10
        }
      },
      "output": {
        "summary": "Returned 10-step action batch after 62.9s",
        "from": "RoboICL PolicyService",
        "fields": {
          "duration_s": 62.9,
          "status": "completed"
        }
      },
      "id": "fold-clothes-24",
      "index": 24
    }, {
      "seq": 447,
      "lane": "llm",
      "role": "execution",
      "stage": "Generate actions / control code",
      "step": 40,
      "time": "14:20:25",
      "op": "act",
      "reported": true,
      "agentRole": "ActionModel",
      "model": "gpt-6-astra",
      "duration": 62.4,
      "tokens": {
        "input": 82997,
        "output": 1422,
        "reasoning": 1021,
        "cached": 0
      },
      "title": "LLM generate · round 5 (act)",
      "input": {
        "summary": "You are the decision policy for a simulated robot benchmark. Do not use shell, web, file tools, or delegate. All required observations are attached. Follow the robot task and action contract in the context below. Images are attached in attachment_index order; match each to its po…",
        "to": "gpt-6-astra",
        "fields": {
          "round": 5,
          "step": 40,
          "input_tokens": 82997,
          "cached_tokens": 0
        }
      },
      "output": {
        "summary": "function_call: act · 10×14 action rows",
        "from": "gpt-6-astra",
        "note": "The left cuff appears pinched. Lift it and begin an inward folding arc with the gripper closed; keep the right arm stationary and reassess retention afterward.",
        "rows": [
          [
            0,
            0,
            0.011,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0.012,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0.012,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0.011,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0.008,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.002,
            0.003,
            0.001,
            0.002,
            -0.004,
            -0.008,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.004,
            0.007,
            0.002,
            0.005,
            -0.008,
            -0.016,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.007,
            0.011,
            0.002,
            0.008,
            -0.014,
            -0.027,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.011,
            0.015,
            0.001,
            0.011,
            -0.02,
            -0.038,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.014,
            0.018,
            0,
            0.014,
            -0.025,
            -0.048,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ]
        ],
        "fields": {
          "output_tokens": 1422,
          "reasoning_tokens": 1021,
          "duration_s": 62.4
        }
      },
      "id": "fold-clothes-25",
      "index": 25
    }, {
      "seq": 455,
      "lane": "role",
      "role": "execution",
      "stage": "Prepare action batch",
      "step": 40,
      "time": "14:21:28",
      "op": "decisions",
      "reported": true,
      "title": "Prepare action batch · round 5 (step 40)",
      "input": {
        "summary": "Convert LLM tool call into 10×14 controller deltas",
        "to": "ActionDispatcher",
        "fields": {
          "step": 40,
          "rows": 10
        }
      },
      "output": {
        "summary": "The left cuff appears pinched. Lift it and begin an inward folding arc with the gripper closed; keep the right arm stati",
        "from": "ActionDispatcher",
        "note": "The left cuff appears pinched. Lift it and begin an inward folding arc with the gripper closed; keep the right arm stationary and reassess retention afterward.",
        "rows": [
          [
            0,
            0,
            0.011,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0.012,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0.012,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0.011,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0,
            0,
            0.008,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.002,
            0.003,
            0.001,
            0.002,
            -0.004,
            -0.008,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.004,
            0.007,
            0.002,
            0.005,
            -0.008,
            -0.016,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.007,
            0.011,
            0.002,
            0.008,
            -0.014,
            -0.027,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.011,
            0.015,
            0.001,
            0.011,
            -0.02,
            -0.038,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.014,
            0.018,
            0,
            0.014,
            -0.025,
            -0.048,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ]
        ]
      },
      "id": "fold-clothes-26",
      "index": 26
    }, {
      "seq": 540,
      "lane": "role",
      "role": "execution",
      "stage": "Execute in environment",
      "step": 49,
      "time": "14:21:34",
      "op": "execute_batch",
      "reported": true,
      "duration": 0.83,
      "title": "Execute in environment · steps 40→50",
      "input": {
        "summary": "Dispatch 10 control steps to RoboDojo simulator",
        "to": "RoboDojo Simulator"
      },
      "output": {
        "summary": "Executed 10 steps (40→50) in 0.83s",
        "from": "RoboDojo Simulator",
        "fields": {
          "executed_steps": 10,
          "step_interval": "[40, 50]",
          "sim_time_s": 0.83
        }
      },
      "id": "fold-clothes-27",
      "index": 27
    }, {
      "seq": 544,
      "lane": "role",
      "role": "context",
      "stage": "Update observation history",
      "step": 50,
      "time": "14:21:35",
      "op": "update_obs",
      "duration": 0.284,
      "reported": true,
      "title": "Update observation history · step 50",
      "input": {
        "summary": "3-camera RGB (left_wrist, head, right_wrist) + 14-DoF robot state at step 50",
        "to": "ContextMemory",
        "fields": {
          "step": 50,
          "cameras": 3,
          "state_dims": 14
        }
      },
      "output": {
        "summary": "Observation buffered into policy context (0.284s)",
        "from": "ContextMemory"
      },
      "id": "fold-clothes-28",
      "index": 28
    }, {
      "seq": 549,
      "lane": "policy",
      "role": "orchestration",
      "stage": "Request / receive policy actions",
      "step": 50,
      "time": "14:21:35",
      "op": "get_action",
      "duration": 103.7,
      "agentRole": "PolicyService",
      "reported": true,
      "title": "Request policy actions · round 6 (step 50)",
      "input": {
        "summary": "Policy service boundary: request 10-step action batch at step 50",
        "to": "RoboICL PolicyService",
        "fields": {
          "round": 6,
          "step": 50,
          "horizon": 10
        }
      },
      "output": {
        "summary": "Returned 10-step action batch after 103.7s",
        "from": "RoboICL PolicyService",
        "fields": {
          "duration_s": 103.7,
          "status": "completed"
        }
      },
      "id": "fold-clothes-29",
      "index": 29
    }, {
      "seq": 554,
      "lane": "llm",
      "role": "execution",
      "stage": "Generate actions / control code",
      "step": 50,
      "time": "14:21:35",
      "op": "act",
      "reported": true,
      "agentRole": "ActionModel",
      "model": "gpt-6-astra",
      "duration": 103.2,
      "tokens": {
        "input": 85512,
        "output": 3043,
        "reasoning": 2588,
        "cached": 0
      },
      "title": "LLM generate · round 6 (act)",
      "input": {
        "summary": "You are the decision policy for a simulated robot benchmark. Do not use shell, web, file tools, or delegate. All required observations are attached. Follow the robot task and action contract in the context below. Images are attached in attachment_index order; match each to its po…",
        "to": "gpt-6-astra",
        "fields": {
          "round": 6,
          "step": 50,
          "input_tokens": 85512,
          "cached_tokens": 0
        }
      },
      "output": {
        "summary": "function_call: act · 10×14 action rows",
        "from": "gpt-6-astra",
        "note": "The left cuff appears retained. Continue folding it inward toward the opposite chest with a gradual descent and closed gripper; keep the right arm stationary and inspect placement before release.",
        "rows": [
          [
            0.016,
            0.019,
            -0.001,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.018,
            0.018,
            -0.002,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.02,
            0.017,
            -0.003,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.021,
            0.016,
            -0.004,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.021,
            0.014,
            -0.004,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.02,
            0.012,
            -0.004,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.018,
            0.01,
            -0.004,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.016,
            0.008,
            -0.003,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.012,
            0.006,
            -0.003,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.009,
            0.004,
            -0.002,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ]
        ],
        "fields": {
          "output_tokens": 3043,
          "reasoning_tokens": 2588,
          "duration_s": 103.2
        }
      },
      "id": "fold-clothes-30",
      "index": 30
    }, {
      "seq": 562,
      "lane": "role",
      "role": "execution",
      "stage": "Prepare action batch",
      "step": 50,
      "time": "14:23:18",
      "op": "decisions",
      "reported": true,
      "title": "Prepare action batch · round 6 (step 50)",
      "input": {
        "summary": "Convert LLM tool call into 10×14 controller deltas",
        "to": "ActionDispatcher",
        "fields": {
          "step": 50,
          "rows": 10
        }
      },
      "output": {
        "summary": "The left cuff appears retained. Continue folding it inward toward the opposite chest with a gradual descent and closed g",
        "from": "ActionDispatcher",
        "note": "The left cuff appears retained. Continue folding it inward toward the opposite chest with a gradual descent and closed gripper; keep the right arm stationary and inspect placement before release.",
        "rows": [
          [
            0.016,
            0.019,
            -0.001,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.018,
            0.018,
            -0.002,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.02,
            0.017,
            -0.003,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.021,
            0.016,
            -0.004,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.021,
            0.014,
            -0.004,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.02,
            0.012,
            -0.004,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.018,
            0.01,
            -0.004,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.016,
            0.008,
            -0.003,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.012,
            0.006,
            -0.003,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ],
          [
            0.009,
            0.004,
            -0.002,
            0.02,
            -0.032,
            -0.065,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            1
          ]
        ]
      },
      "id": "fold-clothes-31",
      "index": 31
    }, {
      "seq": 647,
      "lane": "role",
      "role": "execution",
      "stage": "Execute in environment",
      "step": 59,
      "time": "14:23:24",
      "op": "execute_batch",
      "reported": true,
      "duration": 0.9,
      "title": "Execute in environment · steps 50→60",
      "input": {
        "summary": "Dispatch 10 control steps to RoboDojo simulator",
        "to": "RoboDojo Simulator"
      },
      "output": {
        "summary": "Executed 10 steps (50→60) in 0.9s",
        "from": "RoboDojo Simulator",
        "fields": {
          "executed_steps": 10,
          "step_interval": "[50, 60]",
          "sim_time_s": 0.9
        }
      },
      "id": "fold-clothes-32",
      "index": 32
    }, {
      "seq": 651,
      "lane": "role",
      "role": "context",
      "stage": "Update observation history",
      "step": 59,
      "time": "14:23:25",
      "op": "update_obs",
      "duration": 0.262,
      "reported": true,
      "title": "Update observation history · step 60",
      "input": {
        "summary": "3-camera RGB (left_wrist, head, right_wrist) + 14-DoF robot state at step 60",
        "to": "ContextMemory",
        "fields": {
          "step": 60,
          "cameras": 3,
          "state_dims": 14
        }
      },
      "output": {
        "summary": "Observation buffered into policy context (0.262s)",
        "from": "ContextMemory"
      },
      "id": "fold-clothes-33",
      "index": 33
    }, {
      "seq": 656,
      "lane": "policy",
      "role": "orchestration",
      "stage": "Finish policy session",
      "step": 59,
      "time": "14:23:25",
      "op": "finalize",
      "duration": 0.029,
      "agentRole": "PolicyService",
      "reported": true,
      "title": "Finish policy session (finalize)",
      "input": {
        "summary": "Flush policy logs and close episode session",
        "to": "PolicyService"
      },
      "output": {
        "summary": "Policy session finalized (0.029s)",
        "from": "PolicyService"
      },
      "id": "fold-clothes-34",
      "index": 34
    }, {
      "seq": 661,
      "lane": "role",
      "role": "evaluation",
      "stage": "Read benchmark result",
      "step": 59,
      "time": "14:23:27",
      "op": "result",
      "reported": true,
      "title": "Read benchmark result (native evaluator)",
      "input": {
        "summary": "Episode completed at step 60; query robodojo.native_evaluator",
        "to": "RoboDojo Evaluator"
      },
      "output": {
        "summary": "success = False · score = 0.0",
        "from": "RoboDojo Evaluator",
        "fields": {
          "steps": 60,
          "score": 0.0,
          "success_rate": 0.0,
          "llm_calls": 6,
          "input_tokens": 474984,
          "output_tokens": 14351
        },
        "receipt": {
          "success_rate": 0.0,
          "eval_time": 1,
          "score": 0.0,
          "details": {
            "0": {
              "layout_id": 0,
              "success": false,
              "score": 0.0
            }
          }
        }
      },
      "id": "fold-clothes-35",
      "index": 35
    }]
  };
  const pad = (n) => String(n).padStart(3, '0');
  run.frames = run.frameSteps.map((s) => ({
    step: s,
    files: ['left', 'head', 'right'].map((c) => `${run.frameDir}/${pad(s)}-${c}.${run.frameExt || 'jpg'}`),
  }));
  window.RSI_RUNS = [run];
})();
