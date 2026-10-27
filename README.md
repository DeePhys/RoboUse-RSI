# OpenRSI
```text
OpenRSI/                    
├── cli/                        # 1. 命令行入口 (保持最简)
│   ├── main.py                 # `python -m miniemerge` 的入口
│   └── interactive.py          # 可选：简单的 REPL 交互式终端
│
├── config/                     # (新增) 配置管理，解耦硬编码
│   ├── settings.py             # Pydantic 配置：API Keys, 机器人IP, 模型路径
│   └── prompts.yaml            # 2.2 提示词管理 (System prompt, few-shot examples)
│
├── agent/                      # 2. Agent (大脑)
│   ├── loop.py                 # 核心 ReAct/推理循环 (观察 -> 思考 -> 调用Tool -> 等待结果)
│   ├── llm_client.py           # 2.1 GPT-6 及本地备用模型的统一 API 封装
│   └── context.py              # 组装当前观测、记忆和计划，形成 LLM 的输入上下文
│
├── robot/                      # 3. Robots (小脑与本体)
│   ├── hardware.py             # 3.1 本体设置、图像捕获 (Camera)、关节状态读取
│   ├── primitives.py           # 3.1 动作块/原语定义 (如: move_to_pose, grasp, release)
│   └── policy.py               # 3.2 OpenWAM 策略封装 (将高层指令映射为原语序列或底层控制)
│
├── runtime/                    # (核心优化) 运行时与通信 (替代部分杂乱的 Utils)
│   ├── state.py                # 共享状态管理 (类似 EMERGE 的 ACTION.md/ROBOT_STATE.md，最简可用内存/JSON)
│   └── monitor.py              # 视觉/状态探针监控 (判断原语是否执行成功，触发重试或继续)
│
├── memory/                     # 5. Memory (记忆)
│   ├── store.py                # 5.1 记忆存储 (支持简单的 JSONL 日志或轻量级 Vector DB)
│   └── compressor.py           # 6.1 记忆检索与压缩 (将长历史总结为简短摘要，防止 Context 溢出)
│
├── tools/                      # 6. Tools (LLM 可调用的动作接口)
│   ├── primitive_tools.py      # 6.3 原子操作调用 (将 robot/primitives.py 暴露给 LLM 的 Tool)
│   ├── wam_tool.py             # 6.3 触发 OpenWAM 策略执行的 Tool (如: run_wam_task(instruction="..."))
│   ├── probe_tool.py           # 6.5 探针调用 (主动查询当前环境状态或奖励信号)
│   └── api_tools.py            # 6.4 外部 API 调用 (如查询知识库、天气等)
│   # 注：移除了“训练数据处理”，因为推理框架应保持轻量，训练脚本应独立存放。
│
├── benchmark/                  # 1. Benchmark (评估与环境)
│   ├── env_wrapper.py          # 统一仿真 (Isaac Sim/Mujoco) 和真机的 Gymnasium 风格接口
│   └── tasks.py                # 任务设置 (如 CALVIN / Libero 风格的任务字典和初始状态)
│
├── third_party/                # 4. Third party (第三方库，如 OpenWAM 源码、VGGT 等)
│
└── utils/                      # 7. Utils (底层函数)
    ├── logger.py               # 统一日志记录
    ├── types.py                # 全局数据类型定义 (TypedDict / Dataclass)
    └── helpers.py              # 图像预处理、坐标变换等纯函数
```