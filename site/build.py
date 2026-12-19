#!/usr/bin/env python3
"""Build the DataDriven Weekly review site from the weeks/ archive."""

from __future__ import annotations

import html
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import markdown
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer, SqlLexer

ROOT = Path(__file__).resolve().parents[1]
WEEKS_DIR = ROOT / "weeks"
INDEX_PATH = WEEKS_DIR / "index.json"
STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_OUT = ROOT / "_site"

MD_EXTENSIONS = ["tables", "fenced_code", "sane_lists", "toc", "codehilite"]
MD_CONFIG = {
    "codehilite": {"guess_lang": False, "css_class": "codehilite"},
    "toc": {"permalink": "#", "permalink_class": "heading-anchor", "toc_depth": "2-3"},
}

FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" rx="16" fill="#0f5f5c"/>'
    '<path d="M16 20h14c8.5 0 14 5 14 12s-5.5 12-14 12H16V20zm7 6v12h7c4.5 0 7-2.4 7-6s-2.5-6-7-6h-7z" fill="#fffaf3"/>'
    '<circle cx="48" cy="44" r="5" fill="#e5a93b"/>'
    "</svg>"
)


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def slug_week_id(week_id: str) -> str:
    match = re.fullmatch(r"week-(\d+)", week_id.strip())
    if not match:
        raise ValueError(f"Unsupported week id: {week_id}")
    return f"week-{int(match.group(1)):02d}"


def week_id_from_dir(dirname: str) -> str:
    match = re.fullmatch(r"week-(\d+)", dirname)
    if not match:
        raise ValueError(f"Unsupported week directory: {dirname}")
    return f"week-{int(match.group(1))}"


def pct(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.2f}%"


def num(value: Any, digits: int | None = None) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, float) and digits is not None:
        return f"{value:.{digits}f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def score_tone(value: float | None) -> str:
    """Return semantic tone class for a 0..1 score or 0..100 survival rate."""
    if value is None:
        return "neutral"
    pct_val = value * 100.0 if value <= 1.0 else value
    if pct_val >= 95.0:
        return "good"
    if pct_val >= 80.0:
        return "warn"
    return "bad"


def rank_badge(rank: int | None, participants: int | None) -> str:
    if not rank or not participants:
        return ""
    if rank == 1:
        return f'<span class="medal medal-gold" title="1st of {participants}">Gold · #{rank}/{participants}</span>'
    if rank == 2:
        return f'<span class="medal medal-silver" title="2nd of {participants}">Silver · #{rank}/{participants}</span>'
    if rank == 3:
        return f'<span class="medal medal-bronze" title="3rd of {participants}">Bronze · #{rank}/{participants}</span>'
    return f'<span class="medal medal-plain">#{rank} / {participants}</span>'


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def read_json(path: Path) -> Any:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


MERMAID_FENCE = re.compile(r"```mermaid\s*\n(.*?)```", re.DOTALL)


def rewrite_archive_links(rendered: str) -> str:
    rendered = re.sub(
        r'href="file://[^"]*/(solution\.(?:py|sql))(?:#[^"]*)?"',
        'href="solution.html"',
        rendered,
    )
    rendered = re.sub(r'href="(?:\./)?solution\.(?:py|sql)"', 'href="solution.html"', rendered)
    rendered = re.sub(r'href="(?:\./)?challenge\.md"', 'href="brief.html"', rendered)
    rendered = re.sub(r'href="(?:\./)?notes\.md"', 'href="notes.html"', rendered)
    return rendered


def render_markdown_with_toc(text: str) -> tuple[str, str]:
    if not text.strip():
        return "<p class='muted'>No content archived yet.</p>", ""
    diagrams: list[str] = []

    def stash_mermaid(match: re.Match[str]) -> str:
        diagrams.append(match.group(1).strip("\n"))
        return f"\n\nMERMAIDPLACEHOLDER{len(diagrams) - 1}\n\n"

    md = markdown.Markdown(
        extensions=MD_EXTENSIONS,
        extension_configs=MD_CONFIG,
        output_format="html5",
    )
    rendered = md.convert(MERMAID_FENCE.sub(stash_mermaid, text))
    toc_html = getattr(md, "toc", "") or ""
    if "<li>" not in toc_html:
        toc_html = ""

    for index, diagram in enumerate(diagrams):
        block = (
            '<div class="diagram-card">'
            '<div class="diagram-bar"><span>Architecture diagram</span></div>'
            f'<pre class="mermaid">{esc(diagram)}</pre>'
            "</div>"
        )
        rendered = rendered.replace(f"<p>MERMAIDPLACEHOLDER{index}</p>", block)
        rendered = rendered.replace(f"MERMAIDPLACEHOLDER{index}", block)
    return rewrite_archive_links(rendered), toc_html


def render_markdown(text: str) -> str:
    rendered, _ = render_markdown_with_toc(text)
    return rendered


def highlight_code(code: str, language: str, *, line_numbers: bool = False) -> str:
    lexer = SqlLexer() if language == "sql" else PythonLexer()
    formatter = HtmlFormatter(
        cssclass="codehilite",
        linenos="table" if line_numbers else False,
        anchorlinenos=line_numbers,
        lineanchors="L" if line_numbers else "",
    )
    return highlight(code.rstrip() + "\n", lexer, formatter)


@dataclass
class Week:
    week_id: str
    dirname: str
    path: Path
    catalog: dict[str, Any] = field(default_factory=dict)
    challenge: dict[str, Any] = field(default_factory=dict)
    status: dict[str, Any] = field(default_factory=dict)

    @property
    def brief(self) -> dict[str, Any]:
        return self.challenge.get("brief") or {}

    @property
    def contract(self) -> dict[str, Any]:
        return self.challenge.get("contract") or {}

    @property
    def rules(self) -> dict[str, Any]:
        return self.challenge.get("rules") or {}

    @property
    def result(self) -> dict[str, Any]:
        return self.status.get("result") or {}

    @property
    def title(self) -> str:
        return self.catalog.get("title") or self.brief.get("title") or self.dirname

    @property
    def tagline(self) -> str:
        return self.catalog.get("tagline") or self.brief.get("tagline") or ""

    @property
    def shape(self) -> str:
        return (
            self.catalog.get("shape")
            or self.brief.get("shape")
            or self.contract.get("shape")
            or "stream"
        )

    @property
    def solved(self) -> bool:
        if "solved_on_platform" in self.catalog:
            return bool(self.catalog["solved_on_platform"])
        return bool(self.status.get("submitted") and self.result)

    @property
    def score(self) -> float | None:
        value = self.catalog.get("score")
        if value is None:
            value = self.result.get("score")
        return float(value) if value is not None else None

    @property
    def rank(self) -> int | None:
        value = self.catalog.get("rank")
        if value is None:
            value = self.result.get("rank")
        return int(value) if value is not None else None

    @property
    def participants(self) -> int | None:
        value = self.catalog.get("participants")
        if value is None:
            value = self.result.get("participants")
        return int(value) if value is not None else None

    @property
    def work(self) -> str:
        return str(self.catalog.get("work") or self.result.get("work") or "—")

    @property
    def runtime_s(self) -> float | None:
        val = self.catalog.get("runtime_s")
        if val is None:
            val = self.result.get("runtime_s")
        return float(val) if val is not None else None

    @property
    def href(self) -> str:
        return f"weeks/{self.dirname}/"

    @property
    def short_num(self) -> str:
        return self.dirname.replace("week-", "")

    def solution_path(self) -> Path | None:
        for name in ("solution.py", "solution.sql"):
            candidate = self.path / name
            if candidate.exists():
                return candidate
        return None


def load_catalog() -> dict[str, Any]:
    data = read_json(INDEX_PATH)
    return data if isinstance(data, dict) else {"weeks": []}


def load_weeks() -> tuple[dict[str, Any], list[Week]]:
    catalog = load_catalog()
    by_dir: dict[str, dict[str, Any]] = {}
    for entry in catalog.get("weeks") or []:
        dirname = entry.get("dir") or f"weeks/{slug_week_id(entry['week_id'])}"
        by_dir[Path(dirname).name] = entry

    weeks: list[Week] = []
    for path in sorted(WEEKS_DIR.glob("week-*")):
        if not path.is_dir():
            continue
        dirname = path.name
        catalog_entry = by_dir.get(dirname, {})
        week_id = catalog_entry.get("week_id") or week_id_from_dir(dirname)
        weeks.append(
            Week(
                week_id=week_id,
                dirname=dirname,
                path=path,
                catalog=catalog_entry,
                challenge=read_json(path / "challenge.json") or {},
                status=read_json(path / "artifacts" / "my_status.json") or {},
            )
        )
    weeks.sort(key=lambda w: w.dirname)
    return catalog, weeks


def prefix_for(depth: int) -> str:
    return "" if depth == 0 else "../" * depth


def site_root() -> str:
    raw = os.environ.get("SITE_BASE_PATH", "").strip()
    if not raw or raw == "/":
        return "/"
    if not raw.startswith("/"):
        raw = "/" + raw
    return raw.rstrip("/") + "/"


def page_shell(
    *,
    title: str,
    body: str,
    depth: int,
    current: str,
    weeks: list[Week],
    season_title: str,
    root: str | None = None,
    reading_progress: bool = False,
) -> str:
    prefix = prefix_for(depth) if root is None else root

    nav_items = []
    for week in weeks:
        dot_cls = (
            "dot-gold"
            if week.solved and week.rank == 1
            else "dot-solved"
            if week.solved
            else "dot-practice"
        )
        score_hint = f"{week.score * 100:.0f}%" if week.score is not None else ""
        nav_items.append(
            f'<a class="nav-week{" is-current" if current == week.dirname else ""}" '
            f'href="{prefix}{week.href}">'
            f'<span class="nav-dot {dot_cls}" aria-hidden="true"></span>'
            f'<span class="nav-num">{esc(week.short_num)}</span>'
            f'<span class="nav-title">{esc(week.title)}</span>'
            f'{f"<span class=nav-score>{esc(score_hint)}</span>" if score_hint else ""}'
            "</a>"
        )
    nav_weeks = "\n".join(nav_items)

    progress_bar = '<div class="reading-progress" id="reading-progress" aria-hidden="true"></div>' if reading_progress else ""
    theme_init = (
        "<script>(function(){try{"
        "var t=localStorage.getItem('ddw-theme');"
        "if(!t){t=window.matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light';}"
        "document.documentElement.dataset.theme=t;"
        "}catch(e){}})();</script>"
    )

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="Personal engineering study archive of DataDriven Weekly challenges.">
  <link rel="icon" type="image/svg+xml" href="{prefix}assets/favicon.svg">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600&family=Newsreader:ital,opsz,wght@0,6..72,500;0,6..72,600;1,6..72,400&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
  {theme_init}
  <link rel="stylesheet" href="{prefix}assets/style.css">
  <link rel="stylesheet" href="{prefix}assets/pygments.css">
</head>
<body>
  {progress_bar}
  <a class="skip" href="#content">Skip to content</a>
  <header class="mobile-bar">
    <a class="mobile-brand" href="{prefix}index.html">
      <span class="brand-mark" aria-hidden="true">DW</span>
      <strong>DataDriven Weekly</strong>
    </a>
    <div class="mobile-actions">
      <button type="button" class="icon-btn" data-theme-toggle aria-label="Toggle color theme" title="Toggle theme">
        <span class="theme-icon-sun" aria-hidden="true">☀</span>
        <span class="theme-icon-moon" aria-hidden="true">☾</span>
      </button>
      <button type="button" class="icon-btn" id="menu-toggle" aria-expanded="false" aria-controls="sidebar" aria-label="Toggle navigation">☰</button>
    </div>
  </header>
  <div class="layout">
    <aside class="sidebar" id="sidebar">
      <div class="sidebar-top">
        <a class="brand" href="{prefix}index.html">
          <div class="brand-row">
            <span class="brand-mark" aria-hidden="true">DW</span>
            <div>
              <span class="brand-kicker">Engineering Archive</span>
              <strong>DataDriven Weekly</strong>
            </div>
          </div>
          <span class="brand-season">{esc(season_title)}</span>
        </a>
        <button type="button" class="icon-btn theme-btn" data-theme-toggle aria-label="Toggle color theme" title="Switch light / dark theme">
          <span class="theme-icon-sun" aria-hidden="true">☀</span>
          <span class="theme-icon-moon" aria-hidden="true">☾</span>
        </button>
      </div>
      <nav class="side-nav" aria-label="Site">
        <a class="{'is-current' if current == 'home' else ''}" href="{prefix}index.html">
          <span class="side-ico" aria-hidden="true">◈</span> Season overview
        </a>
        <a class="{'is-current' if current == 'lessons' else ''}" href="{prefix}lessons.html">
          <span class="side-ico" aria-hidden="true">✦</span> Lessons learned
        </a>
      </nav>
      <div class="nav-section-head">
        <p class="nav-label">Season archive</p>
        <span class="nav-count">{len(weeks)}</span>
      </div>
      <nav class="week-nav" aria-label="Weeks">
        {nav_weeks}
      </nav>
      <div class="sidebar-legend" aria-label="Legend">
        <span><i class="nav-dot dot-gold"></i> Gold</span>
        <span><i class="nav-dot dot-solved"></i> Solved</span>
        <span><i class="nav-dot dot-practice"></i> Practice</span>
      </div>
      <p class="disclaimer">Personal review notes. Not affiliated with DataDriven Weekly.</p>
    </aside>
    <div class="sidebar-backdrop" id="sidebar-backdrop"></div>
    <main id="content" class="content">
      {body}
    </main>
  </div>
  <script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>
  <script src="{prefix}assets/app.js"></script>
</body>
</html>
"""


def chip(label: str, kind: str = "") -> str:
    cls = f"chip {kind}".strip()
    return f'<span class="{cls}">{esc(label)}</span>'


def metric(label: str, value: str, sub: str = "", accent: str = "") -> str:
    cls = f"metric {accent}".strip()
    sub_html = f'<small class="metric-sub">{esc(sub)}</small>' if sub else ""
    return f'<div class="{cls}"><span>{esc(label)}</span><strong>{esc(value)}</strong>{sub_html}</div>'


def progress_bar(value_0_to_100: float | None) -> str:
    if value_0_to_100 is None:
        return '<span class="muted">—</span>'
    clamped = max(0.0, min(100.0, value_0_to_100))
    tone = score_tone(clamped)
    return (
        '<div class="meter-cell">'
        f'<span class="meter-val tone-{tone}">{clamped:.1f}%</span>'
        f'<div class="meter-track"><div class="meter-fill tone-{tone}" style="width:{clamped:.1f}%"></div></div>'
        "</div>"
    )


def render_season_chart(weeks: list[Week]) -> str:
    """Render a crisp interactive SVG bar chart of Season 1 scores."""
    scored = [w for w in weeks if w.solved and w.score is not None]
    if not scored:
        return ""
    width = 640
    height = 176
    pad_l, pad_r, pad_t, pad_b = 38, 16, 22, 34
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    n = len(weeks)
    step = plot_w / max(n, 1)
    bar_w = min(28.0, step * 0.62)

    grid_lines = []
    for tick in (50, 75, 90, 100):
        y = pad_t + plot_h * (1.0 - (tick - 40) / 60.0)
        grid_lines.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" class="chart-grid"/>'
            f'<text x="{pad_l - 8}" y="{y + 3.5:.1f}" class="chart-axis" text-anchor="end">{tick}%</text>'
        )

    bars = []
    for i, week in enumerate(weeks):
        cx = pad_l + step * i + step / 2.0
        x = cx - bar_w / 2.0
        if week.solved and week.score is not None:
            val_pct = week.score * 100.0
            norm = max(0.05, min(1.0, (val_pct - 40.0) / 60.0))
            bh = plot_h * norm
            y = pad_t + plot_h - bh
            bar_cls = "chart-bar-gold" if week.rank == 1 else "chart-bar-solved"
            bars.append(
                f'<a href="{week.href}" class="chart-link">'
                f"<title>{esc(week.dirname)} · {esc(week.title)} — {val_pct:.2f}% (Rank #{week.rank}/{week.participants})</title>"
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="5" class="{bar_cls}"/>'
                f'<text x="{cx:.1f}" y="{y - 5:.1f}" class="chart-val" text-anchor="middle">{val_pct:.0f}</text>'
                f'<text x="{cx:.1f}" y="{height - 12}" class="chart-label" text-anchor="middle">W{esc(week.short_num)}</text>'
                "</a>"
            )
        else:
            bh = 10.0
            y = pad_t + plot_h - bh
            bars.append(
                f'<a href="{week.href}" class="chart-link">'
                f"<title>{esc(week.dirname)} · {esc(week.title)} — Practice archive</title>"
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="3" class="chart-bar-practice"/>'
                f'<text x="{cx:.1f}" y="{height - 12}" class="chart-label chart-label-muted" text-anchor="middle">W{esc(week.short_num)}</text>'
                "</a>"
            )

    return f"""
    <section class="panel chart-panel" aria-label="Season score trajectory">
      <div class="panel-head">
        <div>
          <p class="eyebrow">Season trajectory</p>
          <h2>Blind-scoring accuracy across weeks</h2>
        </div>
        <div class="chart-legend">
          <span><i class="swatch swatch-gold"></i> Gold (#1)</span>
          <span><i class="swatch swatch-solved"></i> Scored</span>
          <span><i class="swatch swatch-practice"></i> Practice</span>
        </div>
      </div>
      <div class="chart-wrap">
        <svg viewBox="0 0 {width} {height}" class="season-chart" role="img" aria-label="Bar chart of weekly scores">
          {"".join(grid_lines)}
          {"".join(bars)}
        </svg>
      </div>
    </section>
    """


def week_card(week: Week) -> str:
    status = "Solved on platform" if week.solved else "Practice archive"
    status_kind = "ok" if week.solved else "muted"
    rank = f"#{week.rank} / {week.participants}" if week.rank and week.participants else "—"
    card_accent = (
        "card-gold"
        if week.solved and week.rank == 1
        else "card-podium"
        if week.solved and week.rank in (2, 3)
        else "card-solved"
        if week.solved
        else "card-practice"
    )
    score_bar = ""
    if week.solved and week.score is not None:
        p = week.score * 100.0
        tone = score_tone(p)
        score_bar = (
            f'<div class="card-meter" aria-hidden="true">'
            f'<div class="card-meter-fill tone-{tone}" style="width:{p:.1f}%"></div>'
            "</div>"
        )
    search = " ".join(
        [week.dirname, week.week_id, week.title, week.tagline, week.shape, status]
    ).lower()
    return f"""
    <a class="week-card {card_accent}" href="{week.href}" data-shape="{esc(week.shape)}" data-solved="{str(week.solved).lower()}" data-search="{esc(search)}">
      <div class="week-card-top">
        <span class="week-id">{esc(week.dirname)}</span>
        <div class="card-chips">
          {chip(week.shape, f"shape shape-{week.shape}")}
          {rank_badge(week.rank, week.participants) if week.solved else chip(status, status_kind)}
        </div>
      </div>
      <h2>{esc(week.title)}</h2>
      <p class="card-tagline">{esc(week.tagline)}</p>
      {score_bar}
      <dl class="week-stats">
        <div><dt>Score</dt><dd>{esc(pct(week.score) if week.score is not None else "—")}</dd></div>
        <div><dt>Rank</dt><dd>{esc(rank)}</dd></div>
        <div><dt>Work</dt><dd>{esc(week.work)}</dd></div>
      </dl>
    </a>
    """


def render_home(catalog: dict[str, Any], weeks: list[Week]) -> str:
    solved = [w for w in weeks if w.solved]
    practice = [w for w in weeks if not w.solved]
    scores = [w.score for w in solved if w.score is not None]
    avg = sum(scores) / len(scores) if scores else None
    best = max(scores) if scores else None
    golds = sum(1 for w in solved if w.rank == 1)
    podiums = sum(1 for w in solved if w.rank in (1, 2, 3))
    season = catalog.get("season_title") or "Season"
    cards = "\n".join(week_card(week) for week in weeks)
    body = f"""
    <header class="hero">
      <p class="eyebrow">{esc(catalog.get("season_slug") or "season")} · DataDriven Weekly</p>
      <h1>{esc(season)}</h1>
      <p class="lede">An engineering review desk for every archived challenge: contracts, architecture diagrams, submitted code, blind-scoring breakdowns, and the hidden hazards that slipped past.</p>
    </header>
    <section class="metrics">
      {metric("Archived weeks", str(len(weeks)), f"{len(solved)} solved · {len(practice)} practice")}
      {metric("Solved on platform", str(len(solved)), f"{podiums} podium finishes", "metric-accent")}
      {metric("Average score", pct(avg) if avg is not None else "—", f"Best: {pct(best)}" if best is not None else "")}
      {metric("Gold finishes", str(golds), "Rank #1 finishes", "metric-gold")}
    </section>
    {render_season_chart(weeks)}
    <section class="toolbar" aria-label="Filter weeks">
      <label class="search">
        <span>Search archive</span>
        <div class="search-box">
          <input id="week-search" type="search" placeholder="Filter by title, week, stream, batch…">
          <kbd class="kbd" title="Press / to search">/</kbd>
        </div>
      </label>
      <div class="filters" role="group" aria-label="Week filters">
        <button type="button" class="filter is-active" data-filter="all">All <span class="pill-n">{len(weeks)}</span></button>
        <button type="button" class="filter" data-filter="stream">Stream <span class="pill-n">{sum(1 for w in weeks if w.shape == 'stream')}</span></button>
        <button type="button" class="filter" data-filter="batch">Batch <span class="pill-n">{sum(1 for w in weeks if w.shape == 'batch')}</span></button>
        <button type="button" class="filter" data-filter="solved">Solved <span class="pill-n">{len(solved)}</span></button>
        <button type="button" class="filter" data-filter="practice">Practice <span class="pill-n">{len(practice)}</span></button>
      </div>
    </section>
    <section class="week-grid" id="week-grid">
      {cards}
    </section>
    <p id="empty-filter" class="empty-state hidden">No weeks match that filter.</p>
    """
    return page_shell(
        title=f"{season} · DataDriven Weekly archive",
        body=body,
        depth=0,
        current="home",
        weeks=weeks,
        season_title=season,
    )


def unhandled_hazards(week: Week) -> list[dict[str, Any]]:
    hazards = week.result.get("hazards") or []
    missed = []
    for hazard in hazards:
        if hazard.get("handled") is False and (hazard.get("records") or 0) > 0:
            missed.append(hazard)
    missed.sort(key=lambda h: (h.get("survived_pct") is None, h.get("survived_pct") or 0))
    return missed


def render_lessons(catalog: dict[str, Any], weeks: list[Week]) -> str:
    season = catalog.get("season_title") or "Season"
    rows = []
    total_missed = 0
    stream_missed = 0
    batch_missed = 0
    for week in weeks:
        for hazard in unhandled_hazards(week):
            total_missed += 1
            if week.shape == "stream":
                stream_missed += 1
            else:
                batch_missed += 1
            threatens = ", ".join(hazard.get("threatens") or []) or "—"
            surv = hazard.get("survived_pct")
            search_str = f"{week.dirname} {week.title} {week.shape} {hazard.get('key')} {hazard.get('label')} {threatens} {hazard.get('why') or ''}".lower()
            rows.append(
                f'<tr data-shape="{esc(week.shape)}" data-search="{esc(search_str)}">'
                f'<td><a class="table-week-link" href="{week.href}results.html">{esc(week.dirname)}</a>'
                f"<div class='muted'>{esc(week.title)}</div></td>"
                f"<td>{chip(week.shape, f'shape shape-{week.shape}')}</td>"
                f"<td><code>{esc(hazard.get('key'))}</code><div class='muted'>{esc(hazard.get('label'))}</div></td>"
                f"<td>{progress_bar(float(surv) if surv is not None else None)}</td>"
                f"<td><span class='mono-sm'>{esc(threatens)}</span></td>"
                f"<td>{esc(hazard.get('why') or '—')}</td>"
                "</tr>"
            )
    table = (
        '<table class="data-table" id="lessons-table"><thead><tr><th>Week</th><th>Shape</th><th>Hazard</th>'
        "<th>Survived</th><th>Threatens</th><th>Why it matters</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
        if rows
        else "<p class='muted'>No scored hazard data is archived yet.</p>"
    )
    body = f"""
    <header class="hero compact">
      <p class="eyebrow">Cross-week post-mortem</p>
      <h1>Lessons learned</h1>
      <p class="lede">Every hazard marked unhandled on scored weeks, ordered by survival rate. Use this pre-flight checklist before freezing the next submission.</p>
    </header>
    <section class="metrics">
      {metric("Unhandled hazards", str(total_missed), "Across scored weeks")}
      {metric("Stream hazards", str(stream_missed), "Python streaming runs")}
      {metric("Batch hazards", str(batch_missed), "SQL DAG runs")}
    </section>
    <section class="toolbar" aria-label="Filter lessons">
      <label class="search">
        <span>Search hazards</span>
        <div class="search-box">
          <input id="table-search" type="search" placeholder="Filter by key, column, week, or clue…">
          <kbd class="kbd">/</kbd>
        </div>
      </label>
      <div class="filters" role="group" aria-label="Shape filter">
        <button type="button" class="table-filter is-active" data-tfilter="all">All <span class="pill-n">{total_missed}</span></button>
        <button type="button" class="table-filter" data-tfilter="stream">Stream <span class="pill-n">{stream_missed}</span></button>
        <button type="button" class="table-filter" data-tfilter="batch">Batch <span class="pill-n">{batch_missed}</span></button>
      </div>
    </section>
    <section class="panel table-wrap">
      {table}
    </section>
    """
    return page_shell(
        title=f"Lessons learned · {season}",
        body=body,
        depth=0,
        current="lessons",
        weeks=weeks,
        season_title=season,
    )


def week_subnav(week: Week, current: str) -> str:
    items = [
        ("index.html", "Overview", "overview"),
        ("brief.html", "Brief", "brief"),
        ("notes.html", "Notes", "notes"),
        ("solution.html", "Solution", "solution"),
        ("results.html", "Results", "results"),
    ]
    links = []
    for href, label, key in items:
        cls = "is-current" if current == key else ""
        links.append(f'<a class="{cls}" href="{href}">{label}</a>')
    return f'<nav class="subnav" aria-label="{esc(week.title)} pages">{"".join(links)}</nav>'


def week_pager(week: Week, weeks: list[Week], page: str = "index.html") -> str:
    idx = next((i for i, w in enumerate(weeks) if w.dirname == week.dirname), -1)
    if idx < 0:
        return ""
    prev_w = weeks[idx - 1] if idx > 0 else None
    next_w = weeks[idx + 1] if idx + 1 < len(weeks) else None
    prev_html = (
        f'<a class="pager-card" href="../{prev_w.dirname}/{page}">'
        f'<span class="pager-dir">← Previous week</span>'
        f"<strong>{esc(prev_w.dirname)} · {esc(prev_w.title)}</strong>"
        "</a>"
        if prev_w
        else '<span class="pager-spacer"></span>'
    )
    next_html = (
        f'<a class="pager-card pager-next" href="../{next_w.dirname}/{page}">'
        f'<span class="pager-dir">Next week →</span>'
        f"<strong>{esc(next_w.dirname)} · {esc(next_w.title)}</strong>"
        "</a>"
        if next_w
        else '<span class="pager-spacer"></span>'
    )
    return f'<nav class="pager" aria-label="Adjacent weeks">{prev_html}{next_html}</nav>'


def week_header(week: Week) -> str:
    rank = f"#{week.rank} / {week.participants}" if week.rank and week.participants else "—"
    rt = f"{week.runtime_s:.1f}s" if week.runtime_s is not None else "—"
    return f"""
    <header class="hero compact week-hero">
      <div class="week-hero-top">
        <p class="eyebrow">{esc(week.dirname)}</p>
        <div class="chip-row">
          {chip(week.shape, f"shape shape-{week.shape}")}
          {rank_badge(week.rank, week.participants) if week.solved else chip("Practice archive", "muted")}
          {chip("Solved on platform", "ok") if week.solved else ""}
          {chip(week.challenge.get("status") or week.catalog.get("platform_status") or "archived")}
        </div>
      </div>
      <h1>{esc(week.title)}</h1>
      <p class="lede">{esc(week.tagline)}</p>
    </header>
    <section class="metrics">
      {metric("Score", pct(week.score) if week.score is not None else "—", "", "metric-accent" if week.solved else "")}
      {metric("Rank", rank, "", "metric-gold" if week.rank == 1 else "")}
      {metric("Work", week.work)}
      {metric("Runtime", rt)}
    </section>
    """


def schema_table(columns: list[dict[str, Any]], *, output: bool = False) -> str:
    if not columns:
        return ""
    headers = ["Column", "Type", "Notes"]
    if output:
        headers = ["Column", "Type", "Key", "Null", "Requirements"]
    head = "".join(f"<th>{h}</th>" for h in headers)
    rows = []
    for col in columns:
        notes = col.get("requirements") or col.get("notes") or []
        if isinstance(notes, str):
            notes = [notes]
        note_html = "<br>".join(esc(n) for n in notes) or "—"
        if output:
            key_badge = chip("PK", "ok") if col.get("key") else '<span class="muted">—</span>'
            null_badge = '<span class="muted">nullable</span>' if col.get("nullable") else chip("not null", "shape")
            rows.append(
                "<tr>"
                f"<td><code>{esc(col.get('name'))}</code></td>"
                f"<td><span class='mono-sm'>{esc(col.get('sql_type') or col.get('type'))}</span></td>"
                f"<td>{key_badge}</td>"
                f"<td>{null_badge}</td>"
                f"<td>{note_html}</td>"
                "</tr>"
            )
        else:
            rows.append(
                "<tr>"
                f"<td><code>{esc(col.get('name'))}</code></td>"
                f"<td><span class='mono-sm'>{esc(col.get('type') or col.get('sql_type'))}</span></td>"
                f"<td>{note_html}</td>"
                "</tr>"
            )
    return f'<div class="table-wrap"><table class="data-table"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def sample_table(headers: list[str], rows: list[Any], limit: int = 12) -> str:
    if not headers or not rows:
        return "<p class='muted'>No sample rows archived.</p>"
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body_rows = []
    for row in rows[:limit]:
        if isinstance(row, dict):
            values = [row.get(h) for h in headers]
        elif isinstance(row, (list, tuple)):
            values = list(row)
        else:
            values = [row]
        cells = "".join(
            f"<td>{'<span class=null-val>null</span>' if v is None else esc(v)}</td>"
            for v in values
        )
        body_rows.append(f"<tr>{cells}</tr>")
    extra = (
        f"<p class='muted table-caption'>Showing {min(limit, len(rows))} of {len(rows)} sample rows.</p>"
        if len(rows) > limit
        else ""
    )
    return (
        f'<div class="table-wrap"><table class="data-table mono-cells"><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(body_rows)}</tbody></table></div>{extra}"
    )


def render_stream_sample(week: Week) -> str:
    sample = week.brief.get("sample") or []
    expected = week.brief.get("sample_expected") or []
    blocks = []
    if sample:
        if isinstance(sample[0], str):
            lines = "\n".join(sample)
        else:
            lines = "\n".join(json.dumps(item, ensure_ascii=False) for item in sample)
        blocks.append("<h3>Sample input</h3>" + highlight_code(lines, "python"))
    if expected:
        if isinstance(expected[0], dict):
            headers = list(expected[0].keys())
            blocks.append("<h3>Expected sample rows</h3>" + sample_table(headers, expected, limit=20))
        else:
            blocks.append("<h3>Expected sample rows</h3>" + highlight_code(json.dumps(expected, indent=2), "python"))
    return "\n".join(blocks)


def render_batch_sample(week: Week) -> str:
    blocks = []
    for table in week.brief.get("input_tables") or []:
        columns = table.get("columns") or []
        headers = [c.get("name") for c in columns]
        notes = table.get("notes") or []
        note_html = "".join(f"<li>{esc(n)}</li>" for n in notes)
        blocks.append(
            f"<h3>Raw table <code>{esc(table.get('name'))}</code></h3>"
            f"<p class='muted'>{esc(table.get('row_count') or '')} full rows"
            f"{' · keep last ' + str(table.get('keep_nights')) + ' nights' if table.get('keep_nights') else ''}</p>"
            f"{'<ul>' + note_html + '</ul>' if note_html else ''}"
            f"{schema_table(columns)}"
            f"{sample_table(headers, table.get('rows') or [])}"
        )
    expected = week.brief.get("sample_expected") or []
    output_schema = week.brief.get("output_schema") or []
    if expected:
        headers = [c.get("name") for c in output_schema] or (
            list(expected[0].keys()) if isinstance(expected[0], dict) else []
        )
        blocks.append("<h3>Expected sample output</h3>" + sample_table(headers, expected, limit=20))
    return "\n".join(blocks)


def render_overview(week: Week, weeks: list[Week], season: str) -> str:
    notes = week.brief.get("notes") or []
    note_list = "".join(f"<li>{esc(n)}</li>" for n in notes)
    rules = week.rules
    rule_bits = []
    if rules.get("stream_rows"):
        rule_bits.append(metric("Full-scale rows", num(rules.get("stream_rows"))))
    if rules.get("runtime_cap_s"):
        rule_bits.append(metric("Runtime cap", f"{rules.get('runtime_cap_s')}s"))
    if week.brief.get("hazard_classes"):
        rule_bits.append(metric("Hazard classes", str(week.brief.get("hazard_classes"))))
    takeaways = ""
    notes_md = read_text(week.path / "notes.md")
    match = re.search(r"## 5\. Key Takeaways\n(?P<body>.*)", notes_md, flags=re.DOTALL)
    if match:
        takeaways = f"<section class='panel prose'><h2>Key takeaways</h2>{render_markdown(match.group('body'))}</section>"
    body = f"""
    {week_header(week)}
    {week_subnav(week, "overview")}
    <section class="panel prose">
      <h2>Story</h2>
      <p>{esc(week.brief.get("story") or week.tagline)}</p>
      {f"<blockquote class='callout-warn'>{esc(week.brief.get('warning'))}</blockquote>" if week.brief.get("warning") else ""}
    </section>
    {f'<section class="metrics">{"".join(rule_bits)}</section>' if rule_bits else ''}
    <section class="panel prose">
      <h2>Contract notes</h2>
      {f"<ul>{note_list}</ul>" if note_list else "<p class='muted'>No brief notes archived.</p>"}
      {f"<p class='muted'>{esc(week.contract.get('calendar'))}</p>" if week.contract.get("calendar") else ""}
    </section>
    {takeaways}
    <section class="panel">
      <h2>Explore this week</h2>
      <div class="link-row">
        <a class="button button-primary" href="notes.html">Read the retrospective</a>
        <a class="button" href="solution.html">Inspect solution code</a>
        <a class="button" href="results.html">Scoring &amp; hazards</a>
        <a class="button" href="brief.html">Full challenge brief</a>
      </div>
    </section>
    {week_pager(week, weeks, "index.html")}
    """
    return page_shell(
        title=f"{week.title} · {week.dirname}",
        body=body,
        depth=2,
        current=week.dirname,
        weeks=weeks,
        season_title=season,
    )


def render_brief(week: Week, weeks: list[Week], season: str) -> str:
    input_schema = week.brief.get("input_schema") or []
    output_schema = week.brief.get("output_schema") or []
    sample_html = render_batch_sample(week) if week.shape == "batch" else render_stream_sample(week)
    challenge_md = read_text(week.path / "challenge.md")
    body = f"""
    {week_header(week)}
    {week_subnav(week, "brief")}
    <section class="panel">
      <h2>Output contract</h2>
      <p class="muted">{esc(week.contract.get("output_rule") or "")}</p>
      {schema_table(output_schema, output=True)}
    </section>
    {"<section class='panel'><h2>Input contract</h2>" + schema_table(input_schema) + "</section>" if input_schema else ""}
    <section class="panel">
      <h2>Sample</h2>
      <p class="muted">{esc(week.brief.get("sample_note") or week.contract.get("sample_rule") or "")}</p>
      {sample_html}
    </section>
    <section class="panel prose">
      <h2>Full brief</h2>
      {render_markdown(challenge_md)}
    </section>
    {week_pager(week, weeks, "brief.html")}
    """
    return page_shell(
        title=f"Brief · {week.title}",
        body=body,
        depth=2,
        current=week.dirname,
        weeks=weeks,
        season_title=season,
        reading_progress=True,
    )


def render_notes(week: Week, weeks: list[Week], season: str) -> str:
    rendered_md, toc_html = render_markdown_with_toc(read_text(week.path / "notes.md"))
    toc_panel = (
        f'<aside class="toc-rail" aria-label="On this page">'
        f'<div class="toc-card"><p class="nav-label">On this page</p>{toc_html}</div>'
        "</aside>"
        if toc_html
        else ""
    )
    body = f"""
    {week_header(week)}
    {week_subnav(week, "notes")}
    <div class="doc-grid{' has-toc' if toc_html else ''}">
      <article class="panel prose doc-main">
        {rendered_md}
      </article>
      {toc_panel}
    </div>
    {week_pager(week, weeks, "notes.html")}
    """
    return page_shell(
        title=f"Notes · {week.title}",
        body=body,
        depth=2,
        current=week.dirname,
        weeks=weeks,
        season_title=season,
        reading_progress=True,
    )


def render_solution(week: Week, weeks: list[Week], season: str) -> str:
    path = week.solution_path()
    if path is None:
        code_html = "<p class='muted'>No solution file archived.</p>"
        filename = "—"
        language = "python"
        code = ""
        line_count = 0
        size_kb = 0.0
    else:
        filename = path.name
        language = "sql" if path.suffix == ".sql" else "python"
        code = read_text(path)
        line_count = len(code.splitlines())
        size_kb = len(code.encode("utf-8")) / 1024.0
        code_html = highlight_code(code, language, line_numbers=True)
    starter = week.brief.get("starter_code") or ""
    lang_label = "SQL · DuckDB" if language == "sql" else "Python 3.12"
    body = f"""
    {week_header(week)}
    {week_subnav(week, "solution")}
    <section class="code-window" id="solution-window">
      <div class="code-chrome">
        <div class="code-meta">
          <span class="window-dots" aria-hidden="true"><i></i><i></i><i></i></span>
          <strong class="code-filename">{esc(filename)}</strong>
          <span class="code-pill">{esc(lang_label)}</span>
          <span class="code-stat">{line_count:,} lines · {size_kb:.1f} KB</span>
        </div>
        <div class="code-actions">
          <button type="button" class="chrome-btn" data-wrap-toggle="solution-window">Wrap</button>
          <button type="button" class="chrome-btn chrome-btn-accent" data-copy="solution-source">Copy code</button>
        </div>
      </div>
      <div class="code-banner">
        {"Submitted solution archived directly from the platform run." if week.solved else "Starter / practice template — this week was not solved on the platform."}
      </div>
      <textarea id="solution-source" class="sr-only" readonly>{esc(code)}</textarea>
      <div class="code-body">{code_html}</div>
    </section>
    {f'<section class="panel"><h2>Starter template</h2><div class="code-body">{highlight_code(starter, language)}</div></section>' if starter else ""}
    {week_pager(week, weeks, "solution.html")}
    """
    return page_shell(
        title=f"Solution · {week.title}",
        body=body,
        depth=2,
        current=week.dirname,
        weeks=weeks,
        season_title=season,
    )


def field_table(fields: list[dict[str, Any]]) -> str:
    if not fields:
        return "<p class='muted'>No per-field scores archived.</p>"
    rows = []
    for fld in fields:
        possible = fld.get("possible") or 0
        correct = fld.get("correct") or 0
        wrong = fld.get("wrong") or 0
        missed = fld.get("missed") or 0
        accuracy = (correct / possible * 100.0) if possible else None
        rows.append(
            "<tr>"
            f"<td><code>{esc(fld.get('name'))}</code></td>"
            f"<td class='num'>{esc(num(possible))}</td>"
            f"<td class='num'>{esc(num(correct))}</td>"
            f"<td class='num{' tone-bad' if wrong else ''}'>{esc(num(wrong))}</td>"
            f"<td class='num{' tone-warn' if missed else ''}'>{esc(num(missed))}</td>"
            f"<td>{progress_bar(accuracy)}</td>"
            "</tr>"
        )
    return (
        '<div class="table-wrap"><table class="data-table"><thead><tr>'
        "<th>Field</th><th class='num'>Possible</th><th class='num'>Correct</th><th class='num'>Wrong</th><th class='num'>Missed</th><th>Accuracy</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def hazard_example_drawer(example: Any) -> str:
    if not isinstance(example, dict):
        return ""
    raw = example.get("raw")
    fld = example.get("field")
    exp = example.get("expected")
    got = example.get("got")
    if raw is None and exp is None and got is None:
        return ""
    raw_str = json.dumps(raw, ensure_ascii=False) if isinstance(raw, (dict, list)) else str(raw or "")
    if len(raw_str) > 360:
        raw_str = raw_str[:357] + "…"
    return (
        '<details class="example-drawer">'
        "<summary>Inspect failing example</summary>"
        '<div class="example-body">'
        f"{f'<div><span class=ex-k>Field</span> <code>{esc(fld)}</code></div>' if fld else ''}"
        f"<div><span class='ex-k'>Expected</span> <code class='ex-good'>{esc(json.dumps(exp, ensure_ascii=False))}</code> "
        f"<span class='ex-k'>Got</span> <code class='ex-bad'>{esc(json.dumps(got, ensure_ascii=False))}</code></div>"
        f"{f'<pre class=ex-raw>{esc(raw_str)}</pre>' if raw_str else ''}"
        "</div></details>"
    )


def hazard_table(hazards: list[dict[str, Any]]) -> str:
    if not hazards:
        return "<p class='muted'>No hazard reveal is archived for this week.</p>"
    ordered = sorted(
        hazards,
        key=lambda h: (
            h.get("handled") is True,
            h.get("survived_pct") is None,
            h.get("survived_pct") or 0,
        ),
    )
    n_all = len(ordered)
    n_missed = sum(1 for h in ordered if h.get("handled") is False)
    n_handled = sum(1 for h in ordered if h.get("handled") is True)
    rows = []
    for hazard in ordered:
        handled = hazard.get("handled")
        h_state = "handled" if handled is True else "missed" if handled is False else "other"
        handled_chip = (
            chip("handled", "ok")
            if handled is True
            else chip("unhandled", "bad")
            if handled is False
            else chip("—", "muted")
        )
        threatens = ", ".join(hazard.get("threatens") or []) or "—"
        surv = hazard.get("survived_pct")
        ex_html = hazard_example_drawer(hazard.get("example"))
        search_str = f"{hazard.get('key')} {hazard.get('label')} {threatens} {hazard.get('why') or ''}".lower()
        rows.append(
            f'<tr data-hstate="{h_state}" data-search="{esc(search_str)}">'
            f"<td><code>{esc(hazard.get('key'))}</code><div class='muted'>{esc(hazard.get('label'))}</div></td>"
            f"<td class='num'>{esc(num(hazard.get('rate_pct'), 1))}%</td>"
            f"<td class='num'>{esc(num(hazard.get('records')))}</td>"
            f"<td>{progress_bar(float(surv) if surv is not None else None)}</td>"
            f"<td>{handled_chip}</td>"
            f"<td><span class='mono-sm'>{esc(threatens)}</span></td>"
            f"<td><div>{esc(hazard.get('why') or '—')}</div>{ex_html}</td>"
            "</tr>"
        )
    controls = (
        '<div class="inline-toolbar">'
        '<div class="filters">'
        f'<button type="button" class="hazard-filter is-active" data-hfilter="all">All <span class="pill-n">{n_all}</span></button>'
        f'<button type="button" class="hazard-filter" data-hfilter="missed">Unhandled <span class="pill-n">{n_missed}</span></button>'
        f'<button type="button" class="hazard-filter" data-hfilter="handled">Handled <span class="pill-n">{n_handled}</span></button>'
        "</div>"
        '<input id="hazard-search" class="inline-search" type="search" placeholder="Filter hazards…">'
        "</div>"
    )
    return (
        controls
        + '<div class="table-wrap"><table class="data-table" id="hazard-table"><thead><tr>'
        "<th>Hazard</th><th class='num'>Rate</th><th class='num'>Records</th><th>Survived</th><th>Status</th><th>Threatens</th><th>Why &amp; example</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def render_results(week: Week, weeks: list[Week], season: str) -> str:
    result = week.result
    submissions = week.status.get("submissions") or []
    if not week.status.get("submitted"):
        summary = '<section class="panel"><p class="muted">This week was archived for offline practice. There is no platform score.</p></section>'
        details = ""
    elif not result:
        summary = '<section class="panel"><p class="muted">A submission exists, but the scored result is not archived yet.</p></section>'
        details = ""
    else:
        spurious = result.get("rows_spurious") or 0
        dups = result.get("rows_duplicate") or 0
        summary = f"""
        <section class="metrics">
          {metric("Score", pct(result.get("score")), "", "metric-accent")}
          {metric("Points", f"{num(result.get('points'))} / {num(result.get('possible'))}")}
          {metric("Keys matched", f"{num(result.get('keys_matched'))} / {num(result.get('keys_total'))}")}
          {metric("Spurious / duplicate", f"{num(spurious)} / {num(dups)}", "Penalty rows (-2 each)" if (spurious or dups) else "Clean emission")}
        </section>
        """
        details = f"""
        <section class="panel">
          <h2>Field accuracy</h2>
          {field_table(result.get("fields") or [])}
        </section>
        <section class="panel">
          <h2>Hazard reveal</h2>
          {hazard_table(result.get("hazards") or [])}
        </section>
        """
    sub_rows = []
    for sub in submissions:
        st = sub.get("sanity_status") or "—"
        st_chip = chip(st, "ok" if st == "ok" else "bad" if st == "crashed" else "muted")
        sub_rows.append(
            "<tr>"
            f"<td class='mono-sm'>#{esc(sub.get('submission_id'))}</td>"
            f"<td class='mono-sm'>{esc(sub.get('submitted_at'))}</td>"
            f"<td>{st_chip}</td>"
            f"<td class='num'>{esc(num(sub.get('statements')))}</td>"
            f"<td>{'yes' if sub.get('counts_for_run') else 'no'}</td>"
            "</tr>"
        )
    submissions_html = (
        '<div class="table-wrap"><table class="data-table"><thead><tr>'
        "<th>ID</th><th>Submitted</th><th>Sanity</th><th class='num'>Statements</th><th>Counted</th>"
        f"</tr></thead><tbody>{''.join(sub_rows)}</tbody></table></div>"
        if sub_rows
        else "<p class='muted'>No submissions archived.</p>"
    )
    body = f"""
    {week_header(week)}
    {week_subnav(week, "results")}
    {summary}
    {details}
    <section class="panel">
      <h2>Submissions</h2>
      {submissions_html}
    </section>
    {week_pager(week, weeks, "results.html")}
    """
    return page_shell(
        title=f"Results · {week.title}",
        body=body,
        depth=2,
        current=week.dirname,
        weeks=weeks,
        season_title=season,
    )


def render_404(weeks: list[Week], season: str) -> str:
    root = site_root()
    body = f"""
    <header class="hero compact">
      <p class="eyebrow">404 · Missing page</p>
      <h1>That page is not in the archive</h1>
      <p class="lede"><a class="button button-primary" href="{root}index.html">Return to the season overview</a></p>
    </header>
    """
    return page_shell(
        title="Not found · DataDriven Weekly archive",
        body=body,
        depth=0,
        current="",
        weeks=weeks,
        season_title=season,
        root=root,
    )


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def build(out_dir: Path = DEFAULT_OUT) -> Path:
    catalog, weeks = load_weeks()
    season = catalog.get("season_title") or "Season"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    assets = out_dir / "assets"
    assets.mkdir()
    shutil.copy2(STATIC_DIR / "style.css", assets / "style.css")
    shutil.copy2(STATIC_DIR / "app.js", assets / "app.js")
    write(assets / "favicon.svg", FAVICON_SVG)

    # Rich dark-surface syntax highlighting (GitHub-Dark / One-Dark inspired) for both themes
    pygments_css = HtmlFormatter(style="monokai").get_style_defs(".codehilite")
    write(assets / "pygments.css", pygments_css)

    write(out_dir / "index.html", render_home(catalog, weeks))
    write(out_dir / "lessons.html", render_lessons(catalog, weeks))
    write(out_dir / "404.html", render_404(weeks, season))
    write(out_dir / ".nojekyll", "")

    for week in weeks:
        dest = out_dir / "weeks" / week.dirname
        write(dest / "index.html", render_overview(week, weeks, season))
        write(dest / "brief.html", render_brief(week, weeks, season))
        write(dest / "notes.html", render_notes(week, weeks, season))
        write(dest / "solution.html", render_solution(week, weeks, season))
        write(dest / "results.html", render_results(week, weeks, season))

    manifest = {
        "season_title": season,
        "weeks": [
            {
                "week_id": week.week_id,
                "dir": week.dirname,
                "title": week.title,
                "shape": week.shape,
                "solved_on_platform": week.solved,
                "score": week.score,
            }
            for week in weeks
        ],
    }
    write(out_dir / "manifest.json", json.dumps(manifest, indent=2) + "\n")
    return out_dir


def main() -> None:
    out = build()
    print(f"Built review site at {out}")


if __name__ == "__main__":
    main()
