# 来源记录

许可说明与待确认事项统一见根目录 [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md)，上游通知原文见 [NOTICE](../../NOTICE)。

| 文件 | 内容 |
| --- | --- |
| [integration-sources.json](integration-sources.json) | 迁入代码的固定版本、文件／模块映射、修改和排除范围；独立实现的设计参考边界 |
| [license-inventory.json](license-inventory.json) | 方法、benchmark、policy 和下载资源的覆盖关系、许可证据及待确认项 |

`upstream_files` 相对上游仓库，`locations` 和 `license_file` 相对 RoboUse-RSI 根目录；`module_mapping` 使用 Python 模块名。`design_reference_files` 与顶层 `design_references` 表示设计参考，不表示复制源码。`license_sha256` 校验分发的许可文本，`upstream_license_sha256` 记录上游原件。

新增集成时更新对应记录，保留原版权、适用通知并注明修改。相同 Apache-2.0 条款共用根目录 `LICENSE`，不同作者的 MIT 声明分别保留在 `licenses/`。尚未明确的许可需如实登记。

环境与资源的实际下载版本继续由 `environment/sources/*-sources.json` 和 `robouse_rsi/assets/manifests/` 管理。`tests/test_license_inventory.py` 检查登记覆盖与证据，`pyproject.toml` 的 `license-files` 控制源码包和 wheel 中携带的许可文件。
