# 来源记录

查找一个方法采用的上游版本、对应源码或第三方许可时，可以使用下面两份清单。分发声明和原始版权通知见 [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md) 与 [NOTICE](../../NOTICE)。

| 文件 | 内容 |
| --- | --- |
| [integration-sources.json](integration-sources.json) | 迁入代码的固定版本、文件／模块映射、修改和排除范围；独立实现的设计参考边界 |
| [license-inventory.json](license-inventory.json) | 按方法、基准、策略和下载资源查找适用的许可文件及尚未确认的条款 |

`upstream_files` 相对上游仓库，`locations` 和 `license_file` 相对 RoboUse-RSI 根目录；`module_mapping` 使用 Python 模块名。`design_reference_files` 与顶层 `design_references` 表示设计参考，不表示复制源码。`license_sha256` 校验分发的许可文本，`upstream_license_sha256` 记录上游原件。

新增集成时更新对应记录，保留原版权、适用通知并注明修改。相同 Apache-2.0 条款共用根目录 `LICENSE`，不同作者的 MIT 声明分别保留在 `licenses/`。尚未明确的许可需如实登记。

查找安装器实际下载的源码版本，请使用[环境来源清单](../../environment/sources/)；查找模型权重和任务包，请使用[资产清单](../../assets/manifests/)。维护发行包时，`pyproject.toml` 的 `license-files` 控制随包附带的许可文件，`tests/test_license_inventory.py` 可检查登记项与文件是否对应。
