# utils：不依赖业务层的通用函数

只放跨模块复用、无需理解任务、模型角色或执行流程的函数；不导入其他 RoboUse-RSI 层。

| 代码组 | 职责 |
| --- | --- |
| `validation/` | 有限数值、三维向量与整数校验 |
| `geometry.py` | WXYZ 四元数、旋转向量和矩阵运算 |
| `arrays.py`、`serialization.py` | 数组快照与普通数据转换 |
| `image/` | 图像布局、编解码、缩略图、拼图、PNG 读写、相机矩阵校验 |
| [io/](io/) | JSON 原子替换、YAML 前置元数据读写、JSONL 日志写入 |
| `plugins.py`、`redaction.py` | 加载指定的 Python 扩展、遮盖诊断信息中的凭据 |
| `process.py` | 终止并回收调用方持有的子进程；不查找或清理陌生进程 |
| `hashing.py`、`paths.py`、`random.py` | 哈希、项目路径及随机种子 |

`image/dataset.py` 只保留历史/标准 RGB 图像编码协议，不遍历机器人观测结构。
诊断图片使用通用 `image.encoding.thumbnail_url`；诊断消息和业务语义位于 `context/assembly` 和 `evaluation/detection`。

`atomic_write_json()` 使用同目录唯一临时文件，写完并 fsync 后替换目标；失败会清理临时文件并保留原目标。并发写入得到最后一次完整替换的文档，不提供多文档事务或更新合并。

调用这些函数前应由业务层确认单位、坐标系和数据用途；通用数值校验不能替代机器人动作协议校验。新增依赖业务状态的函数应放入所属子系统，目录边界见 [架构指南](../README.md)。
