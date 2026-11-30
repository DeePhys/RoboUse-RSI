# RoboUse-RSI Project Website

Static project website for **RoboUse-RSI** (`DeePhys`), including the interactive evaluation leaderboard and embedded multi-camera trajectory replay workspace.

## Local Preview

Serve the `website/` directory with any static HTTP server:

```bash
python3 -m http.server -d website 8092
```

Then open `http://127.0.0.1:8092/` in a browser.

## Layout

- `index.html`, `styles.css`, `site.js`: Main project page markup, Cobalt editorial styling, table of contents scrollspy, and quick-start snippet switcher.
- `benchmark-results.json`, `benchmark-results.js`: Evaluation results catalog and interactive benchmark/subset leaderboard renderer.
- `assets/`: Framework and system architecture diagrams, RoboICL demonstration video, Hero visual gallery frames, and self-hosted fonts (`Inter`, `IBM Plex Mono`).
- `ui/`: Self-contained interactive trajectory replay workspace embedded in the Visualization section.
