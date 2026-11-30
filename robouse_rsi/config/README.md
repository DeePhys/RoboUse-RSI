# 配置放在哪里

| 要改什么 | 位置 | 谁读取 |
| --- | --- | --- |
| 一种方法的工作流、组件、提示词或服务绑定 | [methods/](../methods/README.md) 下对应方法的目录 | `methods run` 按方法名称装配 |
| 某个实验的模型、任务、预算或监督条件 | [recipes/experiments/](../recipes/experiments/) | 对应的 Agent、策略或监督入口 |
| 一条可重复执行的 CLI 命令 | [recipes/launch/](../recipes/launch/README.md) | `launch --config` 展开命令与参数 |
| 离线训练的超参数 | [recipes/training/](../recipes/training/) | [微调流程](../../docs/finetuning.md) |
| 资源下载地址、固定版本或校验信息 | [assets/manifests/](../../assets/manifests/) | 下载器和资产检查工具 |
| 多种方法共用的默认值和配置规则 | 本目录 | 配置加载器与校验代码 |

`config/defaults/` 保存 CLI、上下文、记忆等功能的默认值，`config/presets/` 保存方法可通过 `defaults` 引用的组件片段。基准任务参数、通用提示词和参考设置分别位于 `icl/`、`prompts/` 和 `references/`。新增方法专用的提示词放在该方法自己的 `prompts/`。

例如，修改 RoboICL 的默认历史选择规则，编辑 [RoboICL 的 components.yaml](../methods/robo_icl/components.yaml)。只对一次实验调整动作块长度，可以直接预览启动参数：

```bash
robouse-rsi launch --config robouse_rsi/recipes/launch/icl_anchored.yaml --set action_horizon=20 --dry-run
```

模型权重、示范轨迹及实验输出保存在外部资产目录。安装依赖和第三方源码版本见[环境安装指南](../../environment/README.md)。

迁移已有脚本时，命令行使用 `robouse-rsi`，Python 导入使用 `robouse_rsi`。自定义插件的入口组分别为 `robouse_rsi.methods` 和 `robouse_rsi.trial_executors`。
