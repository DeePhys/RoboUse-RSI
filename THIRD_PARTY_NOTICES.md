# Third-party sources and licenses

RoboUse-RSI licenses its own code under [Apache-2.0](LICENSE). Third-party components retain their respective copyrights and licenses. Rights to upstream code must come from its rights holders.

For components under Apache-2.0, the table links to the common license text in the root `LICENSE`. The `licenses/` directory contains the MIT notices from individual copyright holders. Source files retain their copyright and adaptation notices. See [NOTICE](NOTICE) for upstream notices and the [source records](docs/provenance/README.md) for the scope of each adaptation.

| Origin | Applicable Scope in RoboUse-RSI | License |
| --- | --- | --- |
| <a id="roboprobe"></a>[RoboProbe](https://github.com/RoboProbe/RoboProbe) | End-effector goal, motion planning, trajectory context, and related tools | [Apache-2.0](LICENSE) |
| <a id="roboicl"></a>[RoboICL](https://github.com/Mosi-AI/RoboICL) | Expert trajectory, historical selection, action dialogue, and camera-related adaptation | [MIT, with copyright held by the original authors](licenses/RoboICL-MIT.txt) |
| <a id="pyrua-lean"></a>[PyRUA-Lean](https://github.com/DAGroup-PKU/PyRUA-Lean) | Online code session, RoboDojo perception/control; retain its RPent origin | [Apache-2.0](LICENSE) |
| <a id="hexashell"></a>[HexaShell](https://github.com/HexaFuture/HexaShell) | Code sessions, robot API, perception and motion; old shell and general cells recorded separately | [Apache-2.0](LICENSE) |
| <a id="rpent"></a>[RPent / HarnessVLA](https://github.com/RLinf/RPent) | Experience management, perception and control primitives, policy stopping rules, and frozen plans | [Apache-2.0](LICENSE) |
| <a id="spotter"></a>[Spotter](https://github.com/zqc3117/Spotter) | Supervision, screening, model transfer and recovery; the RPent derived portion retains Apache-2.0 | [MIT](licenses/Spotter-MIT.txt) / [Apache-2.0](LICENSE) |
| <a id="emerge-policy"></a>[EMERGE-Policy](https://github.com/EMERGE-Policy/EMERGE-Policy) | Knowledge documents, plan coordination, validation, and shared prompts | At the pinned revision, `docs/LICENSE` contains [Apache-2.0](LICENSE) and `pyproject.toml` declares MIT. Upstream clarification is pending. |
| <a id="robodojo"></a>[RoboDojo](https://github.com/RoboDojo-Benchmark/RoboDojo) | Imported observation and execution adaptation snippets; simulation and task assets to be installed separately | [MIT, with copyright held by the original authors](licenses/RoboDojo-MIT.txt) |
| <a id="flashvla"></a>[FlashVLA](https://github.com/z-lab/flashvla) | Calls to the external Pi0.5 model and processor. Dependencies are installed on demand. | [Apache-2.0](LICENSE) |
| <a id="xpolicylab"></a>[XPolicyLab](https://github.com/XPolicyLab/XPolicyLab) | Image preprocessing, model state, and input transformation adaptation snippets | [Apache-2.0](LICENSE) |

See [upstream sources](docs/provenance/README.md) and the individual method guides for commit hashes, file mappings, and modifications. Shared algorithms span several directories. Use the source file and its provenance entry to identify the applicable license.

**EmbodiedEVO.** The reference revision has no explicit project-level license. RoboUse-RSI implements the method independently and excludes upstream source code, prompts, task recipes, and learned knowledge. See the [integration record](docs/provenance/integration-sources.json) for the implementation boundaries.

**External dependencies and assets.** Separately installed models, benchmarks, weights, datasets, and experience packages are subject to their own terms. Citations and acknowledgments do not replace license notices.

## Licenses for external integrations

The following components are installed separately from the RoboUse-RSI wheel. Retain the license supplied with each component. See the [license inventory](docs/provenance/license-inventory.json) for versions, interfaces, and license files.

| External integration | License and scope at the pinned revision |
| --- | --- |
| RoboCasa, RoboTwin, LIBERO, LIBERO-PRO, robosuite | MIT for code. Check terms for task assets and data separately. |
| OpenWAM, RLinf, FlashVLA, OpenPI | Apache-2.0 for code. OpenPI also includes the Gemma terms. Check each checkpoint separately. |
| SAM3 | SAM License, covering both code and weights; not Apache-2.0 |
| cuRobo | The legacy revision pinned for RoboTwin uses an NVIDIA license. The newer version uses Apache-2.0 with separate asset terms. |
| Isaac Lab / Isaac Sim | Isaac Lab uses BSD-3-Clause, with Apache-2.0 for the mimic component. NVIDIA’s proprietary terms apply to Isaac Sim. |
| LeRobot, LLaMA-Factory, Transformers, MuJoCo, SAPIEN | At the revisions checked, SAPIEN uses MIT and the others use Apache-2.0. Transitive dependencies and binaries retain their own notices. |
| Qwen, Pi0.5 weights, RPent memory, tokenizers, task packages | Consult each model card, dataset declaration, base model agreement, and package notice. Unresolved items are listed below. |
| RoboScope-Kit, user-supplied models, remote services | Not assumed to be covered by RoboUse-RSI license unless verified or specified by version/service agreement |

## Unresolved licensing questions

Before using or distributing these components, check the terms for the version you intend to use.

| Component or asset | Evidence at the reference revision | What to verify |
| --- | --- | --- |
| EMERGE | The pinned `docs/LICENSE` contains Apache-2.0. Package metadata in `pyproject.toml` declares MIT. | Upstream needs to clarify which terms apply. |
| XPolicyLab | The source is attributed, but the original adaptation commit was not recorded. | The Apache license text was checked at a known revision. The original adaptation revision remains unknown. |
| Spotter candidate-selection and branch-collection files | Some `rpc/run_remote_robocasa_*` paths in the source could not be matched to the pinned revision. | The original attribution is retained pending a precise file mapping. Confirmed RPent-derived files carry the corresponding notices. |
| SAM3 source | The environment manifest points to the official repository. A local source record points to the RLinf fork. | The SAM License text was checked. The repository and commit mapping still needs confirmation. |
| RPent memory | The pinned dataset card has no license field. The root LICENSE URL returned 404. | Verify the dataset terms separately from the RPent code license. |
| LIBERO Pi0.5 checkpoint | Fixed version README/LICENSE returns 404 | Weight license to be clarified; 404 does not mean no license. |
| PaliGemma tokenizer | OpenPI includes the Gemma terms; no license acknowledgment is provided for standalone GCS files. | Gemma-related terms and asset scope to be confirmed |
| RoboScope-Kit | The license list does not include the license text for this fixed version. | When using this version, please confirm licensing with the upstream. |
| User-provided checkpoint/API | There is no unified license that applies to all models and services. | Use the specific weights, base model, and service terms for verification. |

This inventory covers registered integrations and download sources. When changing versions or redistributing external runtimes, also check the notices for transitive dependencies and binaries. Rights to redistribute or distill data exported in ShareGPT or LeRobot format depend on the terms for the original data, model, and service.
