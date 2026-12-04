# Learning

To utilize experience from a round for subsequent tasks, experience can be distilled into a draft for the agent to read, or derived from successful trajectories to generate relative action plans that enable re-localization of the target. The workflow selects the timing for distillation, with [Context](../context/README.md) responsible for storing, publishing, and retrieving.

| Entrypoint | Responsibilities |
| --- | --- |
| [interfaces.py](interfaces.py) | Define the experience extraction interface `ExperienceLearner.extract()` and the draft structure |
| [assembly.py](assembly.py) | Select the model extractor or custom Python factory based on the method configuration |
| [distillation/](distillation/) | Generate an experience draft from interaction evidence of a single trial, validate the draft's format and evidence references |
| [plans/](plans/) | Verify the terminal state and action acknowledgments of previously recorded episodes, generating relative action plans from segmented, depth, and action records |

## Distill experience from interactions

HarnessVLA enables experience summarization via `components.exploration.learning.summarize_experience`. By default, the summarization extractor uses the model role configured in the pipeline, or it can be customized using a `distiller.factory` that provides a Python object implementing `extract(evidence, *, cell, images=(), **options)`. Both implementations return `drafts` and `summary`. The exploration workflow uniformly checks the file name, metadata, and evidence references of the entire batch of Markdown drafts before passing them to the experience library for publishing. For configuration and execution details, see [HarnessVLA Guide](../methods/harness_vla/README.md).

EmbodiedEVO generates or revises Skills and Lessons for agents performing tasks based on feedback, and writes them into a knowledge base via `knowledge.write`. The knowledge base manages access rights, versions, and freezing. See [EmbodiedEVO Guide](../methods/embodied_evo/README.md).

## Export a plan from a successful episode

Use `python -m robouse_rsi memory freeze --run <episode directory> --task <task name> --output <plan file>`. For single-episode experiments, the experiment root directory can be passed directly; for multi-episode experiments, specify the exact episode. Export requirements include a successful benchmark final state and available perception and action records. The action block is retained if the environment terminates successfully and the last action block ends prematurely; otherwise, export is denied if the final state is missing, the task fails, or the run is cancelled. See [Native Tools Guide](../../docs/experiments/native-tool-setup.md) for supported perception tools and replay methods.
