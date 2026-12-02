# Project website and demo assets

After installing RoboUse-RSI, run `robouse-rsi website` and open `http://127.0.0.1:8092/`. The homepage includes an architecture overview, an interactive leaderboard, and trajectory replay. Use the `--port` flag to specify a different port. You can also preview the website independently from the source code by running `python3 -m http.server 8092 --bind 127.0.0.1 --directory website/static`. For static deployment, simply publish the contents of the [static directory](static/) and preserve the relative paths.

| Content | File | Update method |
| --- | --- | --- |
| Published benchmark results | [benchmark-results.json](static/benchmark-results.json) | Fill in the method, benchmark, subset, and statistical results according to the existing structure, while updating the data date |
| Homepage media | [assets/](static/assets/) | Name diagrams, preview images, and videos by purpose. Include the license for each bundled font. |
| Demo episodes | [ui/recordings/](static/ui/recordings/) | Each episode directory contains `episode.json` with events and scores, frames from three cameras in `frames/`, and synchronized video. |

See the [benchmark results](../docs/benchmark-results.md) for scoring conventions, episode records, and commands to reproduce the published numbers.

The [gallery catalog](static/ui/recordings/index.json) contains one episode per task. Use the benchmark and method filters to narrow the list. The final event shows the native benchmark verdict.

| Benchmark | Tasks | Methods | Examples |
| --- | ---: | --- | --- |
| RoboDojo | 14 | HarnessVLA, HexaShell, RoboICL, Spotter | Push T, fold clothes, pick up scissors, and pack objects into a box |
| RoboCasa365 | 16 | HarnessVLA | Wash lettuce, rinse the sink basin, prepare coffee, and load the dishwasher |

Each replay pairs a full three-camera video with still frames and recorded events. For example, Spotter’s packing episode includes the reviewer’s risk scores and its decision on a flagged window. The HarnessVLA replays show tool requests followed by recorded feedback. The gallery includes successful and failed runs. Use the published benchmark results to compare success rates across tasks.

Replays labeled with simulation time use the control step and recording frame rate. This clock measures robot motion and excludes model latency. The episode manifest includes a source run identifier when available.

The `/ui/` endpoint of the website and the `/demo/` path of the local trajectory viewer share this read-only material. Your experiments are opened from `robouse-rsi ui /path/to/runs`.

When adding a demonstration, register the episode in the [Playback List](static/ui/recordings/index.json). Write the media path as a relative path from the episode's JSON, verify frame numbers, camera order, and original scores. Before submission, check the authorization scope of the displayed content and remove credentials, private service addresses, and machine paths. Model weights, training set, and test fixtures use external resources located in the project's resource directory.
