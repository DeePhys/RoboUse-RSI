# Context: assembling model inputs

This module organizes current observations, historical interactions, knowledge, and tool information as input to the model. The model history selector is located at [selection/model.py](../selection/model.py), and the editable working context is in [working.py](../working.py). Model connections and request protocols are handled by the service and access layer.

## Choose an implementation

| Implement | Who decides what is retained | Behavior |
| --- | --- | --- |
| Standard ContextBuilder | Preconfigured program selector | Render the selected history, current observations, and tool contracts |
| `context/selection/model.py:ModelHistoryContextBuilder` | Independent model invocation | Select the original index from the given candidate interactions; do not rewrite evidence |
| `context/working.py:WorkingContext` | Current Agent or calling program | Edit the work document; unhandled interactions proceed to the next input round |

### Choose an entry point by interaction protocol

| Caller | Input assembly port | Content provided to the model or strategy |
| --- | --- | --- |
| Structured Agent | [MemoryContext](builder.py), [ModelHistoryContextBuilder](../selection/model.py), or [WorkingContext](../working.py) | The current observation, history, feedback, and callable capabilities compose `DecisionInput`. |
| Action Policy | [ContextStrategy](strategies.py) | Compose the selected interaction, trajectory message, and demonstration into a `ModelContext`. |
| Window supervision | [screening.py](screening.py), [examples.py](examples.py) | Screening and verification using observed, telemetry, and reference samples |

## Input formats

```text
Observation + selected history + task and role instructions + allowed tools
  → ContextBuilder
  → DecisionInput / GenerationInput
  → service adapter → model request
```

General structured generation uses `GenerationInput(prompt, images, schema)`. Action dialogue retains ordered observations, tool calls, replies, and GAP; code control retains submitted code, standard output, exceptions, and image requests; native SDK sessions are maintained by the provider's own message history. Shared memory units do not require all models to use the same wire format.

System commands and tool contracts originate from configuration and actual registration interfaces; the method Prompt is located at `methods/<name>/prompts/`. The selection of modification history and the display format of change history are two separate steps. Image order, observation source, and execution interval must be traceable after conversion.

## Let a model select history

```bash
python -m robouse_rsi methods run --config "${ROBOUSE_RSI_ASSETS}/robouse_rsi/methods/examples/context_model_selection.yaml" --dry-run
```

The example first retains the full candidate history, then allows an independent model to select an index. The model cannot recover records filtered by upstream recent/anchor, nor can it modify the original interaction. Each selection increases the model's call cost, and the run records are saved with the selected index and the actual input.

## Let the agent edit its working context

The same Agent can simultaneously plan, organize context, and write knowledge using tools. `WorkingContext` provides a working document, while `ToolMemory` retains the complete interaction; the two are stored separately.

| Tools | Behavior |
| --- | --- |
| `context.read()` | Read the body text, episode, version, covered index, and character budget |
| `context.replace(content, episode_id, expected_revision, through)` | Atomic replacement work body, stating that the archive prefix has been processed `[0, through)` |
| `memory.read(start=0, limit=10, include_trace=false)` | Retrieve an interaction and its before-and-after observations by original index |
| `memory.inspect(call_id)` | View the detailed trace of a tool call |
| `knowledge.write(path, content)` | Save Skill/Lesson to the knowledge base that is allowed to write. |

For example, when 12 interactions have been submitted, set `through=12`; in the next round, use the new prompt and new interactions after the 12th. Early recorded observations can still be read back. The work prompt is attributed to the caller and cannot override system rules, current observations, tool permissions, or real scores.

When version, episode, index, or length validation fails, the body remains unchanged. The episode reset also clears the working document. `max_chars` only limits the number of characters in the document; unprocessed interactions may still grow, and editing consumes tool and decision budget.

```bash
python -m robouse_rsi methods run --config "${ROBOUSE_RSI_ASSETS}/robouse_rsi/methods/examples/context_agent_managed.yaml" --dry-run
```

Open the required tools in the `allowed_tools` list and configure the model and environment services. The WorkingContext reads the full file; enable this input constructor separately, and disable the other historical truncation and model history selection constructors. The program's Agent can also modify the context through the tool interface, with these calls appearing in the episode timeline.

## Images and model requests

`observation_images.py` and `camera_prompt.py` handle camera calibration and display; `image_budget.py` and `image_window.py` manage image budget; `reference_messages.py` organizes action dialogue and GAP; `cache.py` only describes stable prefix boundaries, with supplier fields generated by the access layer in the request copy.

`screening.py`, `diagnosis.py`, and `posthoc.py` are evidence for risk assessment, diagnosis, and post-hoc review, respectively; these evaluations are completed by the Evaluation module. Image encoding is reused from `utils/image/`, and no simulation privilege truth values are read during context processing.

## When to use each component

Customize ContextBuilder, ModelHistoryContextBuilder, and WorkingContext to integrate with a generic structured Agent. The native tools SDK session, ICL, native cells, and window supervision each maintain their own input protocol and cannot be directly attached to this builder; they should extend the respective method interfaces. The `--dry-run` flag only checks the assembly; the actual model selection or summary quality must be evaluated through task experiments.

[Method Configuration](../../methods/README.md) · [Context Overview](../README.md) · [Services and Roles](../../runtime/services/README.md) · [Record Format](../../runtime/RECORDING.md)
