# 快速开始

## 回放一次实验

在仓库根目录运行以下命令。查看已有轨迹只需要 Python 3。

```bash
python3 -m http.server 8092 --bind 127.0.0.1 --directory website/static
```

打开 `http://127.0.0.1:8092/ui/`，选择 **HexaShell → Pick Up Scissors**。拖动时间线，对照相机图像、模型生成的代码和工具返回值。最后一帧给出任务的原生评分。

## 运行第一个回合

这个例子让 RoboICL 在 RoboDojo 的 `align_blocks` 上直接生成动作。准备一台兼容 Isaac Sim 5.1 的 Linux / NVIDIA RTX 机器，以及 Python 3.10+、Git、uv 和已登录的 Codex CLI。模型调用使用当前账户的额度。[安装与环境](../environment/README.md)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[runtime]'
bash environment/install.sh --env robodojo
python -m robouse_rsi assets robodojo --task align_blocks
```

接受 NVIDIA Omniverse 许可后，在启动仿真的终端设置 `export OMNI_KIT_ACCEPT_EULA=YES`，然后运行随库配置。

```bash
python -m robouse_rsi launch --config robouse_rsi/recipes/launch/roboicl_quickstart.yaml
python -m robouse_rsi ui ./runs/quickstart
```

终端打印 `scored:` 和运行目录时，仿真已完成评分。打开 `http://127.0.0.1:8765`，在新回合中检查第一帧观测、执行的动作和最终评分。示例预算为 10 个控制步。需要完整任务预算时，移除配置中的 `max_steps`。[启动配置](../robouse_rsi/recipes/launch/roboicl_quickstart.yaml) · [轨迹查看器](../robouse_rsi/ui/README.md)
