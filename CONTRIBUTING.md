# Contributing

To change a method’s prompts, history selection, or hyperparameters, start in its method directory. Put reusable algorithms in the subsystem that owns them. Integrate external models and simulators through adapters. [Code architecture](robouse_rsi/README.md) · [Method development](robouse_rsi/methods/README.md)

## Implementation guidelines

- Workflows define execution order and branching. The runner handles calls, budgets, and cancellation. Components make decisions, execute actions, or evaluate outcomes. Document inputs, return values, units, and resource ownership for public interfaces.
- Validate types, values, and required fields when reading configuration. For an unsupported operation, raise `NotImplementedError` with the capability name before causing side effects. Preserve the specific cause of missing dependencies, invalid parameters, and runtime failures.
- The code that creates a process, thread, file, or service connection is responsible for closing it. When changing execution logic, cover partial failures, cancellation, and retries. Preserve the original execution result and environment score.
- Model instructions define behavior. When changing prompts, defaults, output formats, or history selection, check the impact on callers and on existing recordings.
- Store model weights, training demonstrations, full experiment directories, and test fixtures separately. Public website and viewer examples ship with the package as described in the [display data guide](website/README.md). For third-party adaptations, record the source, version, changes, and license. [Source records](docs/provenance/README.md)

## Local checks

Run the checks below from the repository root in your development environment. Frontend checks use Node.js 22. Browser tests also require Chrome or Chromium.

```bash
python -m pip install -e '.[runtime,dev]'
python dev/check_code.py
python dev/check_docs.py
python -m pytest -q
node --test tests/ui_records.test.mjs
```

Set `ROBOUSE_RSI_ASSETS` to the root of your test assets. Tests skip external fixtures they cannot discover automatically. If you explicitly specify an incomplete fixture directory, the tests report an error. In your pull request, list the checks you ran and any integration checks you skipped.

Write guides in English and organize them around the reader’s task. Only the project homepage has both English and Simplified Chinese editions. For a walkthrough, give prerequisites, commands, output locations, and guidance on interpreting results. For a method guide, describe supported settings and differences that affect reproduction. Put development history in the pull request, document limitations next to the relevant instructions, and use repository-relative links.

When adding a new guide, add the entry to the corresponding section on the [repository documentation homepage](docs/README.md).
