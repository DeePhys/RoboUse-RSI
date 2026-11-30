document.querySelectorAll("[data-copy]").forEach((button) => {
  const source = document.getElementById(button.dataset.copy);
  if (!source) return;
  const defaultLabel = button.textContent.trim();
  const statusEl = button.closest(".code-block")?.querySelector('[role="status"]');
  let copyReset;

  button.hidden = false;
  button.addEventListener("click", async () => {
    clearTimeout(copyReset);

    try {
      await navigator.clipboard.writeText(source.textContent);
      button.textContent = "Copied";
      if (statusEl) statusEl.textContent = "Copied to the clipboard.";
    } catch {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(source);
      selection.removeAllRanges();
      selection.addRange(range);
      button.textContent = "Text selected";
      if (statusEl) statusEl.textContent = "Use the browser's copy command to copy the selected text.";
    }

    copyReset = setTimeout(() => {
      button.textContent = defaultLabel;
      if (statusEl) statusEl.textContent = "";
    }, 2500);
  });
});

const QUICKSTART_SNIPPETS = {
  install: {
    label: "Terminal · Setup",
    code: [
      "git clone https://github.com/MichaelGaoZT/OpenRSI.git",
      "cd OpenRSI",
      "python3 -m venv .venv",
      "source .venv/bin/activate",
      "python -m pip install -e '.[runtime]'",
      "",
      "python -m openrsi methods list",
      "python -m openrsi methods run robo_icl --dry-run",
    ].join("\n"),
  },
  method: {
    label: "Terminal · New Method",
    code: [
      "# Scaffold an editable method from a reference template",
      "python -m openrsi methods create my_method --from robo_icl",
      "python -m openrsi methods run my_method --dry-run",
      "",
      "# Or override specific components via YAML inheritance",
      "python -m openrsi methods run \\",
      "  --config openrsi/methods/examples/context_anchors.yaml --dry-run",
    ].join("\n"),
  },
  ui: {
    label: "Terminal · Workspace UI",
    code: [
      "# Launch the local experiment inspection workspace",
      "python -m openrsi ui runs",
      "",
      "# Open in browser to replay cameras, prompts, and telemetry",
      "# http://127.0.0.1:8765",
    ].join("\n"),
  },
};

const cmdTabs = [...document.querySelectorAll("[data-cmd-tab]")];
const setupCommand = document.getElementById("setup-command");
const setupLabel = document.getElementById("setup-command-label");
if (cmdTabs.length && setupCommand) {
  cmdTabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const entry = QUICKSTART_SNIPPETS[tab.dataset.cmdTab];
      if (!entry) return;
      cmdTabs.forEach((t) => t.setAttribute("aria-selected", String(t === tab)));
      setupCommand.textContent = entry.code;
      if (setupLabel) setupLabel.textContent = entry.label;
    });
  });
}

const contents = document.querySelector(".contents");
const contentsLinks = [...contents.querySelectorAll("a")];
const sections = contentsLinks.map((link) => document.querySelector(link.hash));
const contentsDisclosure = contents.closest(".project-toc");
const desktopContents = window.matchMedia("(min-width: 1120px)");
const readingProgress = document.querySelector(".reading-progress");

if (contentsDisclosure) {
  const summary = contentsDisclosure.querySelector("summary");
  const setContentsLayout = () => {
    contentsDisclosure.open = desktopContents.matches;
  };

  desktopContents.addEventListener("change", setContentsLayout);
  setContentsLayout();

  contents.addEventListener("click", (event) => {
    if (!desktopContents.matches && event.target.closest("a")) contentsDisclosure.open = false;
  });
  contentsDisclosure.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !desktopContents.matches && contentsDisclosure.open) {
      contentsDisclosure.open = false;
      summary.focus();
    }
  });
}

function updateContents() {
  const scrollRange = document.documentElement.scrollHeight - window.innerHeight;
  const progress = scrollRange > 0 ? Math.min(1, Math.max(0, window.scrollY / scrollRange)) : 0;
  readingProgress.style.transform = `scaleX(${progress})`;
  const scrollPadding = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop);
  const readingLine = desktopContents.matches ? 160 :
    contentsDisclosure ? scrollPadding + 22 : contents.getBoundingClientRect().bottom + 22;
  let current = 0;

  // A short final section may never reach the reading line.
  if (document.documentElement.scrollHeight - window.scrollY - window.innerHeight < 4) {
    current = sections.length - 1;
  } else {
    for (const [index, section] of sections.entries()) {
      if (section.getBoundingClientRect().top > readingLine) break;
      current = index;
    }
  }

  for (const [index, link] of contentsLinks.entries()) {
    if (index === current) {
      link.setAttribute("aria-current", "location");
    } else {
      link.removeAttribute("aria-current");
    }
  }
}

let pendingContentsUpdate = false;

function scheduleContentsUpdate() {
  if (pendingContentsUpdate) return;
  pendingContentsUpdate = true;
  requestAnimationFrame(() => {
    pendingContentsUpdate = false;
    updateContents();
  });
}

window.addEventListener("scroll", scheduleContentsUpdate, {
  passive: true
});
window.addEventListener("resize", scheduleContentsUpdate);
window.addEventListener("load", scheduleContentsUpdate);
updateContents();

// Motion is progressive enhancement: content remains visible without JavaScript.
// The workflow sequence finishes in 4.4 seconds. The hero has its own pause control.
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
let revealObserver;
let cycleObserver;

function setupMotion() {
  revealObserver?.disconnect();
  cycleObserver?.disconnect();
  document.querySelectorAll(".reveal-pending, .cycle-motion, .intro-motion").forEach((element) => {
    element.classList.remove("reveal-pending", "cycle-motion", "intro-motion");
  });
  document.body.classList.toggle("motion-enabled", !reducedMotion.matches);
  if (reducedMotion.matches || !("IntersectionObserver" in window)) return;

  document.querySelector(".project-heading").classList.add("intro-motion");
  const revealTargets = document.querySelectorAll(
    ".section-head, .article-section > h2, .news-list, .ui-embed, .framework-figure, .detail-strip, .quickstart-grid, .contrib-block, .contribute-callout, .code-block, .community-card, .catalog-row"
  );
  revealObserver = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      entry.target.classList.remove("reveal-pending");
      revealObserver.unobserve(entry.target);
    });
  }, {
    rootMargin: "0px 0px -24px 0px",
    threshold: 0
  });

  revealTargets.forEach((element) => {
    element.classList.add("reveal-target");
    if (element.getBoundingClientRect().top >= window.innerHeight - 24) {
      element.classList.add("reveal-pending");
      revealObserver.observe(element);
    }
  });

  const cycleTarget = document.querySelector(".robot-cycle");
  if (cycleTarget) {
    cycleObserver = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        entry.target.classList.toggle("cycle-motion", entry.isIntersecting);
      });
    }, {
      threshold: 0.55
    });
    cycleObserver.observe(cycleTarget);
  }
}

// Keyboard navigation must never land inside a visually hidden reveal.
document.addEventListener("focusin", (event) => {
  event.target.closest(".reveal-pending")?.classList.remove("reveal-pending");
});
window.addEventListener("hashchange", () => {
  document.querySelectorAll(".reveal-pending").forEach((element) => {
    if (element.getBoundingClientRect().top <= window.innerHeight + 120) {
      element.classList.remove("reveal-pending");
    }
  });
});
reducedMotion.addEventListener("change", setupMotion);
setupMotion();

const hero = document.querySelector(".project-heading");
const heroToggle = document.querySelector(".hero-motion-toggle");
const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)");
let heroInView = false;
let heroPaused = false;
let heroPointerFrame;

function resetHeroPointer() {
  cancelAnimationFrame(heroPointerFrame);
  hero.style.removeProperty("--hero-x");
  hero.style.removeProperty("--hero-y");
}

function updateHeroMotion() {
  const active = heroInView && !document.hidden && !heroPaused && !reducedMotion.matches;
  hero.classList.toggle("hero-animating", active);
  heroToggle.hidden = reducedMotion.matches;
  heroToggle.textContent = heroPaused ? "Resume Background" : "Pause Background";
  if (!active) resetHeroPointer();
}

heroToggle.addEventListener("click", () => {
  heroPaused = !heroPaused;
  updateHeroMotion();
});
hero.addEventListener("pointermove", (event) => {
  if (!finePointer.matches || !hero.classList.contains("hero-animating")) return;
  const bounds = hero.getBoundingClientRect();
  const x = (event.clientX - bounds.left) / bounds.width - 0.5;
  const y = (event.clientY - bounds.top) / bounds.height - 0.5;
  cancelAnimationFrame(heroPointerFrame);
  heroPointerFrame = requestAnimationFrame(() => {
    hero.style.setProperty("--hero-x", `${x * 18}px`);
    hero.style.setProperty("--hero-y", `${y * 12}px`);
  });
});
hero.addEventListener("pointerleave", resetHeroPointer);
document.addEventListener("visibilitychange", updateHeroMotion);
reducedMotion.addEventListener("change", updateHeroMotion);
finePointer.addEventListener("change", resetHeroPointer);
if ("IntersectionObserver" in window) {
  const heroObserver = new IntersectionObserver(([entry]) => {
    heroInView = entry.isIntersecting;
    updateHeroMotion();
  }, {
    threshold: 0
  });
  heroObserver.observe(hero);
} else {
  heroInView = true;
}
updateHeroMotion();
