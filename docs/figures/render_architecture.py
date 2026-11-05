"""Render the current OpenRSI architecture as a publication-style vector figure.

Run from the repository root: .venv/bin/python docs/figures/render_architecture.py
"""
from pathlib import Path

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).resolve().parent
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 10,
                     'svg.fonttype': 'none', 'pdf.fonttype': 42})
fig, ax = plt.subplots(figsize=(16, 10.3))
fig.patch.set_facecolor('white')
ax.set(xlim=(0, 16), ylim=(0, 10.3))
ax.axis('off')
INK = '#243348'
MUTED = '#65748A'
BLUE = '#376696'
GREEN = '#398473'
PURPLE = '#7861A0'
ORANGE = '#AB7540'
EDGE = '#CFD8E3'


def text(x, y, s, size=11, color=INK, weight='normal', ha='left', va='center'):
    return ax.text(x, y, s, fontsize=size, color=color, fontweight=weight,
                   ha=ha, va=va, linespacing=1.5, zorder=5)


def box(x, y, w, h, fill='white', edge=EDGE, radius=.1, lw=1):
    patch = FancyBboxPatch((x, y), w, h,
        boxstyle=f'round,pad=0,rounding_size={radius}',
        facecolor=fill, edgecolor=edge, linewidth=lw, zorder=1)
    ax.add_patch(patch)
    return patch


def arrow(a, b, color=MUTED, bidir=False, dashed=False, rad=0):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle='<->' if bidir else '-|>',
        mutation_scale=13, linewidth=1.35, color=color,
        linestyle=(0, (4, 3)) if dashed else '-',
        connectionstyle=f'arc3,rad={rad}', shrinkA=3, shrinkB=3, zorder=3))


def header(x, y, number, title, subtitle, color):
    box(x, y-.13, .30, .30, color, color, .06)
    text(x+.15, y+.02, number, 10, 'white', 'bold', 'center')
    text(x+.44, y+.02, title, 16, color, 'bold')
    text(x, y-.37, subtitle, 10, MUTED)


text(.55, 9.91, 'OpenRSI', 27, INK, 'bold')
text(3.13, 9.89, 'An extensible architecture for robot self-improvement', 16, MUTED)
ax.plot([.55, 15.45], [9.52, 9.52], color=EDGE, lw=1)

# Configuration enters the runtime, which assembles all layers.
box(5.75, 8.61, 4.5, .62, '#F4F6F9')
text(8, 8.98, 'CLI + CONFIG', 11, INK, 'bold', 'center')
text(8, 8.75, 'Task / workflow / components / service roles', 9, MUTED, ha='center')
arrow((8, 8.61), (8, 8.25))

# Main, peer-level responsibilities.
box(.55, 4.05, 4.45, 4.2, '#F3F6FB', '#B7CAE0')
header(.80, 7.86, '1', 'Methods', 'When and in what order?', BLUE)
box(.80, 6.57, 3.95, .65, 'white', '#D4DFEC')
text(1.00, 6.98, 'Exploration', 12, BLUE, 'bold')
text(1.00, 6.72, 'Attempt → reflect → publish → repeat', 9.5)
text(.86, 6.27, 'Within an attempt', 9, MUTED, 'bold')
for y, name, desc in [(5.72, 'Agent', 'Decision ↔ tool execution'),
                       (5.07, 'Episode', 'Action + optional pre/post checks'),
                       (4.42, 'Window supervision', 'Screen → escalate → repair → verify')]:
    text(1.00, y+.20, name, 11, BLUE, 'bold')
    text(1.00, y-.06, desc, 9.2)

box(5.75, 4.05, 4.5, 4.2, '#F5F4FA', '#C9BFDA')
header(6.00, 7.86, '2', 'Runtime', 'Assemble, execute and account', PURPLE)
for y, title, desc in [
    (6.37, 'Services & assembly', 'Role bindings · sessions · lifecycle'),
    (5.37, 'Execution contexts', 'Budgets · cancellation · concurrency'),
    (4.37, 'Feedback & artifacts', 'Actual steps · memory updates · traces')]:
    box(6.00, y, 4.0, .79, 'white', '#DED7E8')
    text(8, y+.51, title, 12, PURPLE, 'bold', 'center')
    text(8, y+.22, desc, 9, ha='center')
arrow((8, 6.37), (8, 6.16), PURPLE)
arrow((8, 5.37), (8, 5.16), PURPLE)

box(11.00, 4.05, 4.45, 4.2, '#F1F8F5', '#B7D5CB')
header(11.25, 7.86, '3', 'Components', 'How is each operation computed?', GREEN)
for y, title, desc in [
    (6.63, 'Agent + Context', 'Decisions · model-input assembly'),
    (5.94, 'Memory', 'Input · storage · retrieval · experience'),
    (5.25, 'Detection + Intervention', 'State assessment · recovery plans'),
    (4.56, 'Tools + Actions + Perception', 'Capabilities · conversion · grounding')]:
    text(11.45, y+.17, title, 11, GREEN, 'bold')
    text(11.45, y-.10, desc, 9)

# Bidirectional cooperation, not import dependencies.
arrow((5.03, 6.16), (5.72, 6.16), BLUE, bidir=True)
text(5.375, 6.53, 'Control', 8, BLUE, ha='center')
text(5.375, 5.80, 'Results', 8, MUTED, ha='center')
arrow((10.28, 6.16), (10.97, 6.16), GREEN, bidir=True)
text(10.625, 6.53, 'Invoke', 8, GREEN, ha='center')
text(10.625, 5.80, 'Results', 8, MUTED, ha='center')

# Runtime adapters; these do not own workflow policy.
arrow((8, 4.05), (8, 3.43), PURPLE, bidir=True)
text(8.22, 3.75, 'Calls / observations / execution receipts', 9, MUTED)
box(.55, 1.91, 14.9, 1.51, '#FBF7F1', '#DDC8AD')
header(.80, 3.05, '4', 'Integrations', 'Adapt external protocols', ORANGE)
for x, w, title, desc in [
    (4.17, 2.44, 'Providers', 'LLM / agent services'),
    (6.83, 2.44, 'Models', 'Policy / perception'),
    (9.49, 2.44, 'Benchmarks', 'Observe / act / score'),
    (12.15, 3.02, 'Transport', 'HTTP / JSON RPC / inference')]:
    box(x, 2.16, w, .96, 'white', '#E6D8C6')
    text(x+w/2, 2.77, title, 12, ORANGE, 'bold', 'center')
    text(x+w/2, 2.43, desc, 9, ha='center')

# External systems are shown separately from the framework.
for x, w, title, desc, source in [
    (.55, 4.45, 'LLM SERVICES', 'GPT · Qwen · Codex', 5.39),
    (5.75, 4.5, 'MODEL RUNTIMES', 'Pi0.5 · OpenWAM · SAM3', 8.05),
    (11.00, 4.45, 'SIMULATORS', 'RoboDojo · RoboCasa · RoboTwin · LIBERO-PRO', 10.71)]:
    center=x+w/2
    arrow((source, 1.91), (center, 1.38), ORANGE, bidir=True)
    box(x, .71, w, .67, '#FAFBFC', EDGE)
    text(center, 1.14, title, 9, MUTED, 'bold', 'center')
    text(center, .88, desc, 9 if w == 4.5 or x < 1 else 8.3, ha='center')

# Foundation and scope note.
text(.55, .33, 'SUPPORTING MODULES', 8.5, MUTED, 'bold')
text(2.81, .33, 'core: data & contracts    /    utils: common utilities    /    assets: resource preparation    /    analysis: saved-run reports', 9, MUTED)
fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
for ext in ('svg', 'pdf', 'png'):
    path = OUT / f'openrsi-architecture.{ext}'
    fig.savefig(path, dpi=220, facecolor='white', metadata={'Creator': 'OpenRSI'})
    print(path)
plt.close(fig)
