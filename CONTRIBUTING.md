# 贡献指南

为已有方法修改提示词、历史策略或超参，从方法目录开始。新增通用算法放在所属子系统，外部模型或仿真器通过适配器接入。[代码架构](robouse_rsi/README.md) · [方法开发](robouse_rsi/methods/README.md)

## 实现约定

- 工作流处理顺序与分支，Runner 负责调用、预算与取消，组件实现决策、执行或判断。对外接口注明输入、返回值、单位与资源所有权。
- 在配置入口校验类型、取值和必填项。未支持的操作应在产生副作用前抛出带能力名称的 `NotImplementedError`，并保留依赖缺失、参数错误和运行失败各自的原因。
- 由创建者关闭进程、线程、文件和服务连接。修改执行逻辑时覆盖中途失败、取消和重试，保留原始执行结果与环境评分。
- 模型指令属于行为定义。修改方法的 Prompt、默认配置、输出格式或历史选择时，检查对调用者及旧记录的影响。
- 模型权重、训练示范、完整实验目录和测试 fixtures 独立存放。供网站和 UI 公开展示的材料按[展示数据约定](website/README.md)随包分发。接入第三方方法时，注明来源、版本、修改范围和许可。[来源记录](docs/provenance/README.md)

## 本地检查

在仓库根目录的开发环境中运行。前端用 Node.js 22，浏览器测试还需要 Chrome 或 Chromium。

```bash
python -m pip install -e '.[runtime,dev]'
python dev/check_code.py
python dev/check_docs.py
python -m pytest -q
node --test tests/ui_records.test.mjs
```

用 `ROBOUSE_RSI_ASSETS` 指定测试资产根目录。需要外部 fixtures 的测试在没有自动发现资源时会跳过；显式指定的目录缺文件则会报错。提交时说明运行的检查及跳过的集成条件。

文档使用仓库相对链接。每个主题保留一个主要入口；运行指南给出所需资源、可执行命令和结果位置，方法指南注明上游实现范围。

新增指南时，将入口加入[仓库文档首页](docs/README.md)的对应栏目。
