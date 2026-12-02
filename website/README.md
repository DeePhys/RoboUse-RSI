# Project website and demo assets

After installing RoboUse-RSI, run `robouse-rsi website` and open `http://127.0.0.1:8092/`. The homepage includes an architecture overview, an interactive leaderboard, and trajectory replay. Use the `--port` flag to specify a different port. You can also preview the website independently from the source code by running `python3 -m http.server 8092 --bind 127.0.0.1 --directory website/static`. For static deployment, simply publish the contents of the [static directory](static/) and preserve the relative paths.

| Content | File | Update method |
| --- | --- | --- |
| Published benchmark results | [benchmark-results.json](static/benchmark-results.json) | Fill in the method, benchmark, subset, and statistical results according to the existing structure, while updating the data date |
| Homepage media | [assets/](static/assets/) | Name diagrams, preview images, and videos by purpose. Include the license for each bundled font. |
| Demo episodes | [ui/recordings/](static/ui/recordings/) | Each episode directory contains `episode.json` with events and scores, frames from three cameras in `frames/`, and synchronized video. |

See the [benchmark results](../docs/benchmark-results.md) for scoring conventions, episode records, and commands to reproduce the published numbers.

The viewer includes three complete episodes with the outcome reported by each environment.

| Method and task | Benchmark | Control steps | Outcome | What you can inspect |
| --- | --- | ---: | --- | --- |
| RoboICL · Fold Clothes | RoboDojo | 60 | failure | Model generation action blocks, environment feedback, and three-view observations |
| HexaShell · Pick Up Scissors | RoboDojo | 44 | success | Four code generation and execution cycles, tool output, and model usage |
| HarnessVLA · Prepare Coffee | RoboCasa365 Seen | 925 | success | Read task experience, visual localization, and three OpenWAM skill requests |

The scissors and coffee replays show still images sampled at key steps and video of the full episode. The coffee replay uses simulation time. Its source export omits model usage and request durations. For both episodes, `sourceRunId` identifies the original archived run.

The `/ui/` endpoint of the website and the `/demo/` path of the local trajectory viewer share this read-only material. Your experiments are opened from `robouse-rsi ui /path/to/runs`.

When adding a demonstration, register the episode in the [Playback List](static/ui/recordings/index.json). Write the media path as a relative path from the episode's JSON, verify frame numbers, camera order, and original scores. Before submission, check the authorization scope of the displayed content and remove credentials, private service addresses, and machine paths. Model weights, training set, and test fixtures use external resources located in the project's resource directory.
