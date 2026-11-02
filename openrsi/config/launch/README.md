# 配置驱动运行

日常运行修改 YAML 方案，不需要修改 CLI Python 文件。

```bash
# 预览，不启动子进程、模型或仿真
openrsi launch --config openrsi/config/launch/icl_anchored.yaml --dry-run

# 执行；原命令会继续校验参数与资源
openrsi launch --config openrsi/config/launch/icl_anchored.yaml

# 临时覆盖某个 option
openrsi launch --config openrsi/config/launch/icl_anchored.yaml --set action_horizon=20

# 同一入口的 shell 包装
bash openrsi/cli/scripts/launch.sh openrsi/config/launch/icl_anchored.yaml --dry-run
```

没有安装 `openrsi` 可执行命令时，用 `.venv/bin/python -m openrsi.cli.main` 替代。YAML 需要 PyYAML（包含在项目 runtime 依赖中）；常规 CLI 和 JSON 配置不因此增加依赖。

## 格式

```yaml
version: 1
command: icl                 # 也可写 [serve, policy] 或 "serve policy"
arguments: [align_blocks]    # 按命令顺序给出的位置参数
options:
  shots: 0
  provider: codex
  memory_strategy: anchored
  action_horizon: 10
  reasoning_effort: xhigh
```

- `command` 必须是已注册的 OpenRSI 命令，不能是任意 shell 程序，也不能递归调用 `launch`。
- `options` 使用原 CLI 选项名，允许下划线或连字符。例如 `action_horizon` 对应 `--action-horizon`；同一键不能用两种拼法重复声明。
- 标量成为选项值，列表成为多个值；`true` 添加开关，`false`/`null` 不添加开关。因此启用 `--no-screen` 应写 `no_screen: true`。
- 子命令前的选项可按原顺序放在 `arguments` 中。例如工具入口的全局 endpoint 可以写 `arguments: [--endpoint, "http://127.0.0.1:8420", state]`。
- `--set OPTION=VALUE` 覆盖同名 option；值支持 JSON 数字、布尔值、列表或普通字符串。位置参数在 `arguments` 中修改。
- 可选 `python` 指定解释器，默认使用启动 OpenRSI 的解释器。带路径的相对解释器路径相对 YAML 所在目录解析。
- 可选 `cwd` 指定工作目录，相对路径也相对 YAML 所在目录；省略时使用 OpenRSI 项目根目录。`options` 和 `arguments` 内的相对文件路径由目标命令按照该工作目录解释。
- 调用环境的环境变量会被继承。密钥、许可状态及机器环境沿用现有配置机制，不在公共示例中填写。

启动器不使用 shell 拼接执行字符串。外层 `--dry-run` 只验证方案格式和命令路由并预览，目标命令的参数/模型/benchmark 检查在实际执行时进行；若需要目标命令自身的预检，可在 YAML options 中设置它支持的 `dry_run: true` 或 `preflight: true`。

## 配置的分工

| 配置 | 用途 |
| --- | --- |
| `defaults/cli.json` | CLI 的基础默认值与 engine 默认模型表；不包含参数语法 |
| `launch/*.yaml` | 一次具体运行：选择命令、任务、模型、预算和输出位置 |
| 现有模型、agent、pipeline 配置 | 组件定义和角色绑定，继续使用原校验与装配逻辑 |
| Python 配置类与 CLI 参数声明 | 类型约束、必填项、合法取值和跨字段验证 |

覆盖顺序是：`--set` 覆盖方案 options；方案提供的选项覆盖目标 CLI 默认值。未提供的选项仍遵循原有环境变量/配置类的默认规则。方案不是另一套业务执行框架，它最后调用现有 OpenRSI 命令。

agent、policy 服务、policy evaluation、PipelineConfig 的配置文件同时支持 YAML 和 JSON；不会把运行记录、模型协议或其他任意 JSON 资源自动解释为 YAML。

## 示例

- `icl_anchored.yaml`：Codex、xhigh、anchor 记忆、10 步动作窗口。
- `icl_batch.yaml`：独立 ICL 批次；前四个位置参数依次为轨迹数、推理档位、记忆策略、动作窗口。
- `supervised_policy.yaml`：RoboCasa 的 `supervise pi05` 同步监督示例；策略和筛查服务需按原流程准备。RoboDojo 使用 [原生监督入口](../../runtime/supervision/NATIVE.md)，不是该方案。
- `robocasa_smoke.yaml`：通过 benchmark 入口运行 RoboCasa smoke test。
- `policy_server.yaml`：读取现有模型定义并启动服务；先修改模型配置中的权重路径。

这些示例用于明确配置形式，不表示本轮已经运行过对应仿真或模型。
