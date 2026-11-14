"""Render the homepage architecture overview as SVG, PNG and PDF.

Only export needs CairoSVG; --svg-only uses the standard library.
"""

import argparse
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent


def build_svg():
    parts = [
        """<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900" viewBox="0 0 1600 900" role="img" aria-labelledby="title desc">
<title id="title">OpenRSI subsystem architecture</title>
<desc id="desc">Methods configure components and bind five functional roles: Orchestration, Context, Execution, Evaluation and Learning. Components use code or model implementations; one component may fulfill several roles. Shared robotics, runtime and integrations support execution and experiment inspection. These are functional groups, not five required agents or a fixed execution sequence.</desc>
<defs><marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M1 1L8 5L1 9" fill="none" stroke="#8a9bb4" stroke-width="1.8"/></marker></defs>
<rect width="1600" height="900" fill="white"/>"""
    ]

    def box(x, y, w, h, fill, stroke="#dbe3ef", r=16):
        parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}"/>'
        )

    def text(x, y, label, size=19, color="#172b4d", weight=400):
        parts.append(
            f'<text x="{x}" y="{y}" font-family="DejaVu Sans, sans-serif" font-size="{size}" fill="{color}" font-weight="{weight}">{escape(label)}</text>'
        )

    def line(x1, y1, x2, y2, both=False):
        start = ' marker-start="url(#arrow)"' if both else ""
        parts.append(
            f'<path d="M{x1} {y1}L{x2} {y2}" stroke="#8a9bb4" stroke-width="2" fill="none" marker-end="url(#arrow)"{start}/>'
        )

    text(44, 66, "OpenRSI", 44, weight=700)
    text(287, 65, "Infrastructure for robot agents and self-improvement", 27, "#63738e")
    box(44, 104, 1512, 120, "#f5f7fc")
    text(68, 141, "METHOD DEFINITIONS", 15, "#63738e", 600)
    text(68, 184, "Settings & prompts", 25, weight=600)
    text(431, 184, "Components + role bindings + communication protocols", 23)
    text(1342, 184, "methods/", 18, "#63738e")
    line(800, 229, 800, 262)
    text(44, 285, "FIVE FUNCTIONAL ROLES", 15, "#63738e", 600)
    text(1050, 285, "CODE / MODEL IMPLEMENTATIONS", 15, "#63738e", 600)
    columns = [
        (
            "Orchestration",
            "orchestration/",
            "#eef5ff",
            "#2879e8",
            [
                "Agents & workflows",
                "Plans & recovery",
                "Supervision & handoff",
                "Exploration · freeze · test",
            ],
        ),
        (
            "Context",
            "memory/",
            "#fff8eb",
            "#b48228",
            [
                "History & demonstrations",
                "Selection & retrieval",
                "Model input assembly",
                "Knowledge & versions",
            ],
        ),
        (
            "Execution",
            "execution/",
            "#ecfaf6",
            "#179989",
            [
                "Action chunks & policies",
                "Persistent Python sessions",
                "Skills & tool dispatch",
                "Budgets & receipts",
            ],
        ),
        (
            "Evaluation",
            "evaluation/",
            "#fff1f5",
            "#be5889",
            [
                "Detection & verification",
                "Diagnosis & evidence",
                "Task & cost metrics",
                "Experiment comparisons",
            ],
        ),
        (
            "Learning",
            "learning/",
            "#f5f0ff",
            "#7857d9",
            [
                "Experience distillation",
                "Skill / Lesson drafts",
                "Revision & validation",
                "Reusable plans",
            ],
        ),
    ]
    for i, (title, path, fill, color, rows) in enumerate(columns):
        x = 44 + i * 306
        box(x, 306, 288, 258, fill)
        text(x + 18, 348, title, 25, color, 600)
        text(x + 18, 377, path, 16, "#63738e")
        for j, row in enumerate(rows):
            text(x + 18, 420 + 36 * j, row, 17)
    text(
        44,
        599,
        "One component may fulfill multiple roles; methods determine the workflow.",
        19,
        "#63738e",
    )
    text(44, 654, "SHARED CAPABILITIES & INFRASTRUCTURE", 15, "#63738e", 600)
    for x, title, subtitle in [
        (44, "Robotics", "Perception · motion · representations"),
        (558, "Runtime", "Services · resources · records"),
        (1072, "Integrations", "Models · simulators · robots"),
    ]:
        box(x, 672, 484, 104, "#f5f7fc")
        text(x + 22, 712, title, 24, weight=600)
        text(x + 22, 750, subtitle, 18, "#63738e")
    box(44, 800, 1512, 64, "#f5f7fc")
    text(68, 841, "INSPECT EXPERIMENTS", 15, "#63738e", 600)
    text(390, 841, "Model inputs & outputs  ·  Execution feedback  ·  Task results & costs", 22)
    return "".join(parts) + "</svg>\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg-only", action="store_true")
    args = parser.parse_args()
    svg = build_svg().encode()
    (OUT / "openrsi-architecture.svg").write_bytes(svg)
    if not args.svg_only:
        import cairosvg

        cairosvg.svg2png(bytestring=svg, write_to=str(OUT / "openrsi-architecture.png"), scale=2)
        cairosvg.svg2pdf(bytestring=svg, write_to=str(OUT / "openrsi-architecture.pdf"))


if __name__ == "__main__":
    main()
