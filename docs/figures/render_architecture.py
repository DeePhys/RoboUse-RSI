"""Render the implemented subsystem layout as SVG, PNG and PDF.

Only export needs CairoSVG; --svg-only uses the standard library.
"""

import argparse
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parent


def build_svg():
    parts = [
        """<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1000" viewBox="0 0 1600 1000" role="img" aria-labelledby="title desc">
<title id="title">OpenRSI subsystem architecture</title>
<desc id="desc">Research entry points compose Orchestration, Memory, Execution and Evaluation. Shared robotics algorithms, runtime facilities and integrations support these subsystems. Boxes show ownership, not unrestricted Python imports.</desc>
<defs><marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M1 1L8 5L1 9" fill="none" stroke="#8a9bb4" stroke-width="1.8"/></marker></defs>
<rect width="1600" height="1000" fill="white"/>"""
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
    text(287, 65, "Composable robot self-improvement", 27, "#63738e")
    text(1320, 62, "v0.4  /  SYSTEM", 18, "#63738e")
    box(44, 104, 1512, 112, "#f5f7fc")
    text(68, 140, "RESEARCH ENTRY POINTS", 15, "#63738e", 600)
    text(68, 181, "Methods & presets", 23, weight=600)
    text(490, 181, "Configuration & CLI", 23, weight=600)
    text(1040, 181, "UI · inspect · replay · compare", 23, weight=600)
    line(800, 222, 800, 258)
    text(44, 276, "CORE SUBSYSTEMS", 15, "#63738e", 600)
    columns = [
        (
            "Orchestration",
            "orchestration/",
            "#eef5ff",
            "#2879e8",
            [
                "Agents & collaboration",
                "Plans & recovery",
                "Decision / supervision loops",
                "Exploration · freeze · test",
            ],
        ),
        (
            "Memory",
            "memory/",
            "#fff8eb",
            "#b48228",
            [
                "Storage & retrieval",
                "History & demonstrations",
                "Context & image budgets",
                "Knowledge · distill · version",
            ],
        ),
        (
            "Execution",
            "execution/",
            "#ecfaf6",
            "#179989",
            [
                "Actions & policy calls",
                "Persistent Python sessions",
                "Skills & tool dispatch",
                "Budgets & execution receipts",
            ],
        ),
        (
            "Evaluation",
            "evaluation/",
            "#fff1f5",
            "#be5889",
            [
                "Detection & verification",
                "Evidence & record readers",
                "Metrics & paired comparisons",
                "Evaluation runners",
            ],
        ),
    ]
    for i, (title, path, fill, color, rows) in enumerate(columns):
        x = 44 + i * 386
        box(x, 296, 354, 285, fill)
        text(x + 22, 339, title, 26, color, 600)
        text(x + 22, 368, path, 16, "#63738e")
        for j, row in enumerate(rows):
            text(x + 22, 414 + 39 * j, row, 17)
        if i < 3:
            line(x + 359, 447, x + 380, 447, both=True)
    line(800, 590, 800, 617, both=True)
    box(44, 630, 1512, 112, "#f4f0fc")
    text(68, 674, "Robotics", 26, "#7857d9", 600)
    text(68, 711, "robotics/", 16, "#63738e")
    text(350, 683, "Perception & spatial measurement", 22)
    text(965, 683, "Kinematics · planning · control", 22)
    text(44, 782, "SHARED INFRASTRUCTURE", 15, "#63738e", 600)
    for x, title, subtitle in [
        (44, "Runtime", "Services · resources · hosts · records"),
        (558, "Integrations", "Models · environments · transport"),
        (1072, "Core & configuration", "Contracts · schemas · validated settings"),
    ]:
        box(x, 800, 484, 115, "#f5f7fc")
        text(x + 22, 843, title, 24, weight=600)
        text(x + 22, 882, subtitle, 17, "#63738e")
    text(
        44,
        958,
        "Capabilities have one owner; methods compose them through explicit contracts.",
        20,
        "#63738e",
    )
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
