# Shared utilities

Only include functions for cross-module reusability, without understanding tasks, model roles, or execution flows; do not import other RoboUse-RSI layers.

| Code Group | Responsibilities |
| --- | --- |
| `validation/` | Finite numeric, 3D vector, and integer validation |
| `geometry.py` | WXYZ Quaternion, Rotation Vector, and Matrix Operations |
| `arrays.py`, `serialization.py` | Array snapshot and ordinary data conversion |
| `image/` | Image layout, codec, thumbnail, puzzle, PNG read/write, camera matrix validation |
| [io/](io/) | JSON atomic substitution, YAML pre-metadata read/write, JSONL log writing |
| `plugins.py`, `redaction.py` | Load a specified Python extension and hide credentials in diagnostic output |
| `process.py` | Terminate and reclaim the subprocess held by the caller; do not search for or clean up stray processes |
| `hashing.py`, `paths.py`, `random.py` | Hash, project path, and random seed |

`image/dataset.py` retains only the historical/standard RGB image encoding protocol and does not traverse the robot observation structure.
Diagnostic images use the `image.encoding.thumbnail_url` property; diagnostic messages and business semantics are located in `context/assembly` and `evaluation/detection`.

`atomic_write_json()` creates a unique temporary file in the same directory, replaces the target file after writing and fsyncing, and cleans up the temporary file on failure while preserving the original target. Concurrent writes result in the last fully replaced document, and does not support multi-document transactions or merge updates.

Before calling these functions, the business layer must confirm the units, coordinate system, and data purpose; general numerical validation cannot replace robot action protocol validation. New functions dependent on business state should be placed within their respective subsystems, directory boundaries see [Architecture Guide](../README.md).
