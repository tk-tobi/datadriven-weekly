from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

BUILD_PATH = Path(__file__).resolve().parents[1] / "site" / "build.py"
SPEC = importlib.util.spec_from_file_location("review_site_build", BUILD_PATH)
build_mod = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules["review_site_build"] = build_mod
SPEC.loader.exec_module(build_mod)

build = build_mod.build
load_weeks = build_mod.load_weeks
slug_week_id = build_mod.slug_week_id


def test_slug_week_id():
    assert slug_week_id("week-1") == "week-01"
    assert slug_week_id("week-13") == "week-13"


def test_load_weeks_includes_archived_season():
    catalog, weeks = load_weeks()
    assert catalog["season_title"] == "The Gauntlet"
    assert [week.dirname for week in weeks][:3] == ["week-01", "week-02", "week-03"]
    assert any(week.dirname == "week-13" and week.solved for week in weeks)


def test_build_writes_review_pages(tmp_path: Path):
    out = build(tmp_path / "site")
    index = (out / "index.html").read_text(encoding="utf-8")
    lessons = (out / "lessons.html").read_text(encoding="utf-8")
    week = (out / "weeks" / "week-13" / "index.html").read_text(encoding="utf-8")
    results = (out / "weeks" / "week-13" / "results.html").read_text(encoding="utf-8")
    notes = (out / "weeks" / "week-01" / "notes.html").read_text(encoding="utf-8")
    brief = (out / "weeks" / "week-05" / "brief.html").read_text(encoding="utf-8")
    solution = (out / "weeks" / "week-11" / "solution.html").read_text(encoding="utf-8")
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))

    assert "The Gauntlet" in index
    assert "The Timecard" in index
    assert "Lessons learned" in lessons
    assert "badge_whole" in lessons
    assert "The Timecard" in week
    assert "Field accuracy" in results
    assert "double_tap" in results
    assert "Hazard Analysis" in notes
    assert 'class="mermaid"' in notes
    assert "file://" not in notes
    assert 'href="solution.html"' in notes
    assert "payments" in brief.lower() or "Close" in brief
    assert "Handler" in solution or "process" in solution
    week13_notes = (out / "weeks" / "week-13" / "notes.html").read_text(encoding="utf-8")
    assert 'class="mermaid"' in week13_notes
    assert 'href="./solution.sql"' not in week13_notes
    assert 'href="solution.html"' in week13_notes
    assert (out / "assets" / "style.css").exists()
    assert (out / ".nojekyll").exists()
    assert manifest["weeks"]
    assert "setup.env" not in index
    assert 'href="../../assets/style.css"' in week
    assert not (out / "weeks" / "week-14").exists()
    not_found = (out / "404.html").read_text(encoding="utf-8")
    root = build_mod.site_root()
    assert f'href="{root}assets/style.css"' in not_found
    assert f'href="{root}index.html"' in not_found
    assert 'href="assets/style.css"' not in not_found


def test_load_weeks_ignores_uncatalogued_directories(tmp_path: Path, monkeypatch):
    weeks_dir = tmp_path / "weeks"
    archived = weeks_dir / "week-01"
    stray = weeks_dir / "week-14"
    archived.mkdir(parents=True)
    stray.mkdir()
    (weeks_dir / "index.json").write_text(
        json.dumps(
            {
                "season_title": "The Gauntlet",
                "weeks": [
                    {
                        "week_id": "week-1",
                        "dir": "weeks/week-01",
                        "title": "The Handoff",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(build_mod, "WEEKS_DIR", weeks_dir)
    monkeypatch.setattr(build_mod, "INDEX_PATH", weeks_dir / "index.json")

    _, weeks = load_weeks()
    assert [week.dirname for week in weeks] == ["week-01"]
