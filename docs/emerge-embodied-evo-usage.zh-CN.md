# EMERGE / EmbodiedEvo 简明 usage

分支 `user/fyhong/emerge-embodiedevo-v03`。本轮代码仅本地提交，没有 push。
准备好的原生环境与实验在 `ssh 5090`，根目录：

```bash
BASE=/home/ubuntu/fyhong/openrsi_v03_validation
cd "$BASE/OpenRSI"
```

当前环境已装好，可直接复用。新机器的基础安装为
`python -m pip install -e '.[runtime]'`；RoboDojo/Isaac Sim、模型服务和 LeRobot
须使用各自兼容的独立环境，安装细节见[环境指南](../environment/README.md)和
[原生模型准备](native-tool-setup.md)，不能仅凭基础安装启动仿真。

## 从内置 UI 启动和查看

本机终端转发正在运行的界面：

```bash
ssh -L 18773:127.0.0.1:18773 -L 18774:127.0.0.1:18774 5090
```

打开 `http://127.0.0.1:18773`，可查看并选择已配置的有限预算 Test。
`18774` 可重跑补充 reset / Test 权限检查，也能查看物体操作尝试记录。Start 启动，Cancel 请求停止；关浏览器不会停止实验。
每次仅运行一个 GPU 仿真，不要同时在两个页面启动。EMERGE 查看 Plan/Recovery/Check，
Evo 查看 submissions、native steps、total controls、resets 和时间额度。

若 UI server 已停止，在 5090 启动：

```bash
"$BASE/environments/datasets/bin/python" -m openrsi ui "$BASE/runs" \
  --port 18773 --launch-manifest "$BASE/worklogs/ui-experiments-final.json"
```

模型调用需要本机 Astra relay 在线，并在本机另一个 PowerShell 运行交付目录内的 courier：

```powershell
$env:OPENRSI_COURIER_LIMIT='96'
$env:OPENRSI_COURIER_SECONDS='7200'
E:/Anaconda/python.exe .\astra_courier.py
```

courier 只转发到现有 `127.0.0.1:18932`，模型凭据留在本机。代码错误会保留已有动作；
基础设施错误和达到额度会明确结束，日志在 `worklogs/ui-jobs-final/` 或 `ui-jobs-boundaries/`。

## 配置新实验

EMERGE 通用例子为 `openrsi/config/emerge.orchestration.example.json`，原生已跑配置在
`$BASE/worklogs/emerge_full_ui_v6-native.json`。
Evo 通用例子为 `openrsi/config/embodied_evo.robodojo.example.json`；本机已跑配置为
`$BASE/worklogs/evo-source-same-ui.json` 和 `evo-test-same-layout1-ui.json`。
复制后修改 task/seed/layout、模型服务、预算和输出目录，并把命令加入自己的 UI manifest。
新 Playground 必须换新的 `knowledge_root` / `frozen_root`；已有 freeze 不允许覆盖。
Test 设置 `phase=test`、读已有冻结目录，禁用 reset 和 knowledge.write/freeze；每次新进程运行。

启动预览（不启动模型/仿真）：

```bash
"$BASE/environments/datasets/bin/python" -m openrsi agent \
  --config openrsi/config/embodied_evo.robodojo.example.json --dry-run
"$BASE/environments/datasets/bin/python" -m openrsi agent \
  --config openrsi/config/emerge.orchestration.example.json --dry-run
```

## 读取训练数据

原始动作及动作前后图像在 `runs/<回合组>/...`。训练数据路径从
`worklogs/capability-camera-checked-audit-all.json` 取，使用独立 datasets 环境：

```python
from lerobot.datasets.lerobot_dataset import LeRobotDataset
ds = LeRobotDataset("openrsi/native", root="审计中的 segment 绝对路径", video_backend="pyav")
print(len(ds), ds[0]["action"], ds.meta.video_keys)
```

普通 robot 和 VLM 数据在 `runs/datasets-synchronized/`；修复后的真实
LLM→Pi0.5 robot_instruction 在 `runs/datasets-instruction-fixed/`。
早期中断的两步恢复数据在 `runs/recovered-stopped-diagnostics/`，任务结果未知并有独立质量标签。
三类数据与失败轨迹均保留，动作成功回执不等于任务成功。
详细覆盖、来源、对照结果和限制见[验收报告](validation/emerge-embodied-evo-v03-capabilities-20261108.md)。
