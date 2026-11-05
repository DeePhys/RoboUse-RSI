"""Render the OpenRSI overview; geometry and icons are authored for this project.

SVG needs only Python. PNG/PDF export requires CairoSVG in the drawing environment:
    python -m pip install cairosvg
    python docs/figures/render_architecture.py
    python docs/figures/render_architecture.py --svg-only

Visual references, without copied assets: RLinf and RPent official overview figures.
See README.md in this directory for scope and source links.
"""
import argparse
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent
INK = "#172B4D"
MUTED = "#63738E"
BLUE = "#2879E8"
TEAL = "#179989"
PURPLE = "#7857D9"
PINK = "#BE5889"


def build_svg():
    parts = ['''<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1000" viewBox="0 0 1600 1000" role="img" aria-labelledby="title desc">
<title id="title">OpenRSI — composable robot self-improvement</title>
<desc id="desc">Optional research workflows coordinate trials, evaluation, experience refinement, knowledge freezing and testing. Inside a trial, memory, an LLM planner, optional supervision and execution tools cooperate through runtime and external adapters. Real interactions feed logs, a read-only UI and training export. This is a conceptual capability map, not an import graph or a claim that all method and benchmark combinations are supported.</desc>
<defs>
  <linearGradient id="workflow" x1="0" x2="1" y1="0" y2="1"><stop stop-color="#EEF5FF"/><stop offset="1" stop-color="#F5F0FF"/></linearGradient>
  <linearGradient id="agent" x1="0" x2="1" y1="0" y2="1"><stop stop-color="#308CF6"/><stop offset="1" stop-color="#3760D8"/></linearGradient>
  <linearGradient id="runtime" x1="0" x2="1"><stop stop-color="#4D67D9"/><stop offset="1" stop-color="#685BD2"/></linearGradient>
  <linearGradient id="env" x1="0" x2="1"><stop stop-color="#7B61D8"/><stop offset="1" stop-color="#9863CF"/></linearGradient>
''']
    for name, color in [("blue", BLUE), ("muted", "#8A9BB4"), ("purple", PURPLE), ("teal", TEAL)]:
        parts.append(f'<marker id="{name}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M 1 1 L 8 5 L 1 9" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></marker>')
    parts.append('</defs><rect width="1600" height="1000" fill="#FFFFFF"/>')

    def rect(x, y, w, h, fill="white", stroke="none", r=14, extra=""):
        parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" {extra}/>')

    def text(x, y, value, size=18, fill=INK, weight=400, anchor="start", spacing=None):
        extra = f' letter-spacing="{spacing}"' if spacing is not None else ""
        parts.append(f'<text x="{x}" y="{y}" font-family="DejaVu Sans, sans-serif" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{extra}>{escape(value)}</text>')

    def path(d, color="#8A9BB4", width=2, marker=None, both=False, dash=False):
        props = f' marker-end="url(#{marker})"' if marker else ""
        if both:
            props += f' marker-start="url(#{marker})"'
        if dash:
            props += ' stroke-dasharray="5 6"'
        parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"{props}/>')

    def circle(x, y, radius, fill, stroke="none", width=2):
        parts.append(f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>')

    def icon(name, x, y, color, scale=1):
        parts.append(f'<g transform="translate({x} {y}) scale({scale})" fill="none" stroke="{color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">')
        shapes = {
            "terminal": '<rect x="1" y="3" width="26" height="21" rx="4"/><path d="m6 9 4 4-4 4m8 0h7"/>',
            "stack": '<path d="m14 2 13 7-13 7L1 9Zm-13 13 13 7 13-7M1 16l13 7 13-7"/>',
            "brain": '<path d="M14 5C8-2 0 5 5 11c-7 4-2 13 4 10 0 6 5 7 5 2Zm0 0c6-7 14 0 9 6 7 4 2 13-4 10 0 6-5 7-5 2ZM8 8l6 4m6-4-6 4m-6 7 6-4 6 4"/>',
            "eye": '<path d="M1 14s5-9 13-9 13 9 13 9-5 9-13 9S1 14 1 14Z"/><circle cx="14" cy="14" r="4"/>',
            "tools": '<path d="m3 25 13-13M17 3a7 7 0 0 0-8 8L2 18a4 4 0 0 0 6 6l7-7a7 7 0 0 0 9-9l-6 6-5-5 6-6Z"/>',
            "nodes": '<rect x="1" y="1" width="9" height="9" rx="2"/><rect x="18" y="1" width="9" height="9" rx="2"/><rect x="10" y="19" width="9" height="9" rx="2"/><path d="M5 10v5h18v-5m-9 5v4"/>',
            "chart": '<rect x="1" y="2" width="26" height="23" rx="4"/><path d="M7 19v-6m7 6V7m7 12v-9"/>',
            "database": '<ellipse cx="14" cy="6" rx="12" ry="4"/><path d="M2 6v15c0 5 24 5 24 0V6M2 13c0 5 24 5 24 0"/>',
            "file": '<path d="M6 1h12l6 6v20H6Zm12 0v7h6M10 13h10m-10 5h10m-10 5h6"/>',
            "check": '<circle cx="14" cy="14" r="12"/><path d="m8 14 4 4 8-9"/>',
            "snow": '<path d="M14 1v26M3 8l22 12M3 20 25 8m-16-4 5 4 5-4m-10 20 5-4 5 4"/>',
            "spark": '<path d="m14 1 3 9 10 4-10 3-3 10-4-10-9-3 9-4Zm10 0v5m-3-3h6"/>',
        }
        parts.append(shapes[name])
        parts.append('</g>')

    def pill(x, y, w, label, fill, color, size=14):
        rect(x, y, w, 27, fill, r=13)
        text(x+w/2, y+18.5, label, size, color, 500, "middle")

    def layer(x, w, num, title, fill):
        rect(x, 298, w, 48, fill, r=10)
        text(x+17, 329, num, 13, "#FFFFFF", 600)
        text(x+46, 329, title, 19, "#FFFFFF", 600)

    # A quiet title and one dominant workflow band, rather than repeated prose.
    text(32, 58, "OpenRSI", 40, INK, 700)
    text(238, 57, "Composable robot self-improvement", 24, MUTED)
    pill(1390, 30, 178, "FRAMEWORK  v0.3", "#F0F4FA", MUTED, 13)
    path("M32 83H1568", "#E3EAF3", 1)

    rect(32, 108, 1536, 151, "url(#workflow)", "#DDE6F6", 18)
    icon("nodes", 55, 130, PURPLE)
    text(96, 151, "Research loop", 23, INK, 600)
    text(56, 185, "Campaign / Exploration", 16, MUTED)
    pill(56, 207, 135, "OPTIONAL", "#E8E0FA", PURPLE, 12)
    stages = [(344, "Run trials", "agent", "Task execution"),
              (580, "Evaluate", "check", "Native scores"),
              (816, "Refine", "spark", "Experience / skills"),
              (1052, "Freeze", "snow", "Fixed knowledge"),
              (1288, "Test", "chart", "Fresh sessions")]
    for i, (x, title, symbol, sub) in enumerate(stages):
        rect(x, 132, 204, 91, "#FFFFFF", "#DDE4F3", 12)
        icon("brain" if symbol == "agent" else symbol, x+16, 148, PURPLE, .85)
        text(x+52, 167, title, 18, INK, 600)
        text(x+16, 201, sub, 14, MUTED)
        if i < 4:
            path(f'M{x+211} 177h18', PURPLE, marker="purple")
    path("M1488 232v9H445v-10", "#9D8BC5", 1.5, marker="purple", dash=True)
    text(969, 277, "Configured trials and knowledge reuse", 13, MUTED, anchor="middle")
    path("M634 260v30", PURPLE, marker="purple")

    # Main layers; algorithms remain independent of the system adapters.
    layer(32, 228, "01", "Experiment", TEAL)
    layer(284, 692, "02", "Agent & algorithms", "url(#agent)")
    layer(1000, 248, "03", "Execution", "url(#runtime)")
    layer(1272, 296, "04", "Environments", "url(#env)")
    rect(32, 358, 228, 379, "#F1F9F6", "#D8ECE4", 14)
    rect(284, 358, 692, 379, "#F1F7FF", "#D6E5F8", 14)
    rect(1000, 358, 248, 379, "#F3F4FE", "#DFE1F6", 14)
    rect(1272, 358, 296, 379, "#F8F4FE", "#E9DFF7", 14)

    icon("terminal", 54, 381, TEAL, 1.4)
    text(54, 447, "CLI + YAML", 23, INK, 600)
    for y, title, sub in [(491, "Task & scene", "Benchmark / seed"),
                           (555, "Model roles", "Planner / reviewer"),
                           (619, "Method & budget", "Tools / memory")]:
        text(54, y, title, 17, INK, 600)
        text(54, y+25, sub, 14, MUTED)
    pill(54, 682, 183, "Validate → launch", "#DDF1EA", TEAL, 14)
    path("M264 545h15", TEAL, marker="teal")

    text(308, 390, "WITHIN A TRIAL", 12, BLUE, 600, spacing=1.2)
    text(952, 390, "methods + components", 12, MUTED, anchor="end")
    # Memory and supervision flank the planner; supervision is explicitly optional.
    rect(306, 413, 164, 116, "#FFF9ED", "#ECDDAB", 12)
    icon("stack", 322, 430, "#B78A31", .85)
    text(322, 480, "Memory & Skill", 16, "#795B21", 600)
    text(322, 507, "Retrieve / compose", 12, "#947C4D")
    rect(506, 413, 245, 116, "url(#agent)", r=14)
    icon("brain", 523, 431, "#FFFFFF", 1)
    text(565, 453, "LLM / VLM", 22, "#FFFFFF", 600)
    text(523, 486, "Observe · plan · decide", 17, "#FFFFFF", 500)
    text(523, 511, "Context + active plan", 13, "#E2ECFF")
    rect(788, 413, 164, 116, "#FFF2F7", "#ECD1E0", 12)
    icon("eye", 805, 430, PINK, .85)
    text(805, 480, "Supervision", 17, "#914569", 600)
    text(805, 506, "Detect / intervene", 12, "#A66C86")
    path("M477 466h21", BLUE, marker="blue", both=True)
    path("M760 466h20", "#8A9BB4", marker="muted", both=True, dash=True)
    pill(804, 538, 132, "optional", "#F5E5EF", PINK, 12)

    # One planner can choose direct actions, code or policy delegation.
    path("M629 531v37", BLUE, 2.5, marker="blue")
    rect(400, 579, 441, 100, "#FFFFFF", "#C9DCF5", 12)
    icon("tools", 418, 593, BLUE, .8)
    text(451, 615, "Perception & action tools", 20, INK, 600)
    for x, w, label in [(418, 122, "Primitives"), (550, 125, "Python cells"), (685, 138, "VLA / WAM")]:
        pill(x, 634, w, label, "#EAF2FF", BLUE, 13)
    path("M397 625H370V551H560v-15", BLUE, 1.8, marker="blue")
    text(309, 709, "Observation + execution feedback → next decision", 14, BLUE)
    path("M846 625H984", BLUE, 2.3, marker="blue", both=True)
    text(911, 604, "tool calls", 12, MUTED, anchor="middle")

    icon("nodes", 1022, 383, "#5B65C1", 1.2)
    text(1022, 441, "Runtime", 24, INK, 600)
    text(1022, 473, "Assembly · services", 16, MUTED)
    text(1022, 501, "Roles · sessions", 16, MUTED)
    text(1022, 529, "Budgets · recording", 16, MUTED)
    path("M1022 553H1226", "#D7DCF1", 1)
    text(1022, 587, "Integrations", 20, "#5C60B4", 600)
    text(1022, 619, "LLM / policy providers", 15, MUTED)
    text(1022, 648, "Benchmark adapters", 15, MUTED)
    pill(1020, 684, 208, "Local · HTTP · RPC", "#E5E7FA", "#5C60B4", 14)
    path("M1251 546h18", PURPLE, 2.2, marker="purple", both=True)

    # A small original robot/table illustration anchors the physical-world layer.
    rect(1310, 385, 220, 122, "#EFE7FB", r=12)
    path("M1332 480h176m-154 0v10m131-10v10", "#AE99CD", 3)
    path("M1362 472l15-30 31-21 21 24 26-8", "#8061BA", 10)
    for x, y in [(1377, 442), (1408, 421), (1429, 445)]:
        circle(x, y, 7, "#FFFFFF", "#8061BA", 3)
    path("M1455 437l9-8m-9 8 8 9m1-17 10 3m-11 14 11-3", "#8061BA", 3)
    rect(1474, 461, 19, 18, "#D5AC70", r=3)
    text(1296, 545, "Observe · act · score", 20, "#7954A8", 600)
    for y, label in [(584, "RoboDojo"), (615, "RoboCasa  /  RoboTwin"), (646, "LIBERO  /  LIBERO-PRO")]:
        circle(1300, y-5, 3, "#A283CA")
        text(1312, y, label, 16, MUTED)
    text(1296, 706, "Models & assets installed separately", 12, MUTED)

    # Evidence is downstream of real execution. UI and training are sibling outputs.
    path("M1124 740v29", PURPLE, 1.8, marker="purple", dash=True)
    rect(32, 783, 1536, 149, "#F7F9FC", "#E0E7F0", 16)
    text(54, 816, "EVERY RUN LEAVES REUSABLE EVIDENCE", 12, MUTED, 600, spacing=1.3)
    icon("file", 57, 844, BLUE, 1.2)
    text(106, 861, "Interaction records", 21, INK, 600)
    text(106, 891, "LLM · Policy · Benchmark · Runtime", 16, MUTED)
    text(106, 915, "Formatted JSON + images + video", 13, MUTED)
    path("M491 868h39", "#8A9BB4", marker="muted")
    icon("chart", 563, 845, TEAL, 1.15)
    text(612, 861, "Live UI & analysis", 21, INK, 600)
    text(612, 891, "Inspect calls, feedback and trajectories", 15, MUTED)
    text(612, 915, "Read-only view of the same records", 13, MUTED)
    path("M492 868v-38H1050v26", "#8A9BB4", 1.5, marker="muted")
    icon("database", 1081, 844, PURPLE, 1.2)
    text(1130, 861, "Training datasets", 21, INK, 600)
    text(1130, 891, "Multimodal ShareGPT · LeRobot v3", 15, MUTED)
    text(1130, 915, "Export from eligible, recorded interactions", 13, MUTED)

    text(32, 969, "core  /  shared contracts       utils  /  common utilities       assets  /  resource preparation", 13, MUTED)
    text(1568, 969, "Conceptual data flow · availability depends on the selected workflow", 12, MUTED, anchor="end")
    parts.append('</svg>')
    return "\n".join(parts) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg-only", action="store_true")
    args = parser.parse_args()
    svg = OUT / "openrsi-architecture.svg"
    svg.write_text(build_svg(), encoding="utf-8")
    print(svg)
    if args.svg_only:
        return
    import cairosvg

    for suffix in ("png", "pdf"):
        dest = svg.with_suffix(f".{suffix}")
        if suffix == "png":
            cairosvg.svg2png(url=str(svg), write_to=str(dest), output_width=3200)
        else:
            cairosvg.svg2pdf(url=str(svg), write_to=str(dest))
        print(dest)


if __name__ == "__main__":
    main()
