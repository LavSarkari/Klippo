"""Tests for Klippo MCP V2 ergonomics: next hints, help, beats_plan, render_mode, and branching."""

from __future__ import annotations

import inspect
from pathlib import Path

from klippo.envelope import ok_response
from klippo.server import (
    klippo_beats_plan,
    klippo_branch_create,
    klippo_branch_list,
    klippo_branch_switch,
    klippo_help,
    klippo_project_create,
    klippo_render_video,
    klippo_scene_render_html,
    klippo_style_apply,
    klippo_timeline_get,
)


def test_ok_response_optional_next_hints() -> None:
    plain = ok_response({"x": 1}, "ok")
    assert "next" not in plain

    with_hints = ok_response(
        {"x": 1},
        "ok",
        next=[{"tool": "klippo_qa_inspect", "reason": "Verify output"}],
    )
    assert with_hints["next"] == [{"tool": "klippo_qa_inspect", "reason": "Verify output"}]


def test_render_video_tool_exposes_render_mode() -> None:
    sig = inspect.signature(klippo_render_video)
    assert "render_mode" in sig.parameters
    assert sig.parameters["render_mode"].default == "ffmpeg"


def test_klippo_help_returns_v2_capabilities() -> None:
    res = klippo_help()
    assert res["ok"] is True
    data = res["data"]
    assert data["render_modes"] == ["ffmpeg", "unified"]
    assert len(data["beat_types"]) == 8
    assert "snappy" in data["spring_presets"]
    assert "editorial_pill" in data["caption_presets"]
    assert "talking_head" in data["workflows"]
    assert res.get("next")

    scoped = klippo_help(topic="ab_test_branches")
    assert scoped["ok"] is True
    assert list(scoped["data"]["workflows"].keys()) == ["ab_test_branches"]


def test_klippo_beats_plan_and_validation() -> None:
    bad = klippo_beats_plan([])
    assert bad["ok"] is False
    assert bad["error"]["code"] == "VALIDATION_ERROR"

    res = klippo_beats_plan(
        [
            "Render costs dropped 80% this quarter.",
            "Before vs after switching to spring physics.",
            "Run uv sync to install locally.",
            "First plan beats, then render, finally inspect.",
        ],
        style_id="klippo-paper-board",
        aspect_ratio="1:1",
    )
    assert res["ok"] is True
    assert res["data"]["beat_count"] == 4
    assert res["data"]["valid"] is True
    types = [b["type"] for b in res["data"]["plan"]["beats"]]
    assert types == ["metric_chart", "split_compare", "code_terminal", "step_flow"]
    assert all(len(b["sfx"]) >= 1 for b in res["data"]["plan"]["beats"])
    assert res.get("next")


def test_timeline_branch_workflow_and_safety(tmp_path: Path) -> None:
    pdir = str(tmp_path / "proj_branches")
    created = klippo_project_create(pdir, "Branch Test", aspect_ratio="9:16")
    assert created["ok"] is True
    assert created.get("next")

    # Reject path traversal in branch name
    bad_name = klippo_branch_create(pdir, "../escape")
    assert bad_name["ok"] is False
    assert bad_name["error"]["code"] == "VALIDATION_ERROR"

    # Style main branch
    klippo_style_apply(pdir, "klippo-clean-cuts")
    b_res = klippo_branch_create(pdir, "hook_b", description="Paper board experiment", switch=True)
    assert b_res["ok"] is True
    assert b_res["data"]["active"] == "hook_b"

    # Duplicate branch rejected
    dup = klippo_branch_create(pdir, "hook_b")
    assert dup["ok"] is False

    # Mutate hook_b
    klippo_style_apply(pdir, "klippo-paper-board")
    tl_b = klippo_timeline_get(pdir)
    assert tl_b["data"]["style"]["style_id"] == "klippo-paper-board"

    # Switch back to main -> should restore klippo-clean-cuts and auto-save hook_b
    sw_main = klippo_branch_switch(pdir, "main")
    assert sw_main["ok"] is True
    assert sw_main["data"]["style_id"] == "klippo-clean-cuts"

    # Switch back to hook_b -> auto-saved paper-board style persists
    sw_b = klippo_branch_switch(pdir, "hook_b")
    assert sw_b["ok"] is True
    assert sw_b["data"]["style_id"] == "klippo-paper-board"

    listed = klippo_branch_list(pdir)
    assert listed["ok"] is True
    assert listed["data"]["count"] == 2
    assert listed["data"]["active"] == "hook_b"
    assert any(b["name"] == "main" and not b["is_active"] for b in listed["data"]["branches"])

    # Switching to unknown branch fails cleanly
    missing = klippo_branch_switch(pdir, "does_not_exist")
    assert missing["ok"] is False
    assert missing["error"]["code"] == "NOT_FOUND"


def test_custom_html_scene_validation_and_mp4_render(tmp_path: Path) -> None:
    pdir = str(tmp_path / "proj_custom_html")
    assert klippo_project_create(pdir, "Custom HTML Test", aspect_ratio="1:1")["ok"] is True

    # Validation checks
    empty = klippo_scene_render_html(pdir, "   ", "bad.mp4")
    assert empty["ok"] is False and empty["error"]["code"] == "VALIDATION_ERROR"

    traversal = klippo_scene_render_html(pdir, "<html></html>", "../evil.mp4")
    assert traversal["ok"] is False and traversal["error"]["code"] == "PATH_DENIED"

    bad_mode = klippo_scene_render_html(pdir, "<html></html>", "bad.mp4", output_mode="gif")
    assert bad_mode["ok"] is False and bad_mode["error"]["code"] == "VALIDATION_ERROR"

    odd_dim = klippo_scene_render_html(pdir, "<html></html>", "odd.mp4", width=321, height=320)
    assert odd_dim["ok"] is False and odd_dim["error"]["code"] == "VALIDATION_ERROR"

    # Real end-to-end Chromium -> FFmpeg image2pipe render using injected KlippoMotion + Inter font
    html = """<!doctype html>
<html>
<head><style>
  html, body { margin: 0; width: 100%; height: 100%; background: #0f1117;
    display: flex; align-items: center; justify-content: center;
    font-family: "Inter", sans-serif; color: #f59e0b; }
  #box { font-size: 42px; font-weight: 800; }
</style></head>
<body>
  <div id="box"></div>
  <script>
    window.renderFrame = function(i, t, props, seed) {
      const el = document.getElementById('box');
      el.textContent = (props && props.label) || 'KLIPPO';
      const s = (window.KlippoMotion && window.KlippoMotion.spring)
        ? window.KlippoMotion.spring(t, 'snappy')
        : Math.min(1, t * 2);
      el.style.transform = 'scale(' + (0.6 + 0.4 * s).toFixed(4) + ')';
    };
  </script>
</body>
</html>"""
    res = klippo_scene_render_html(
        pdir,
        html,
        "bespoke_card.mp4",
        width=320,
        height=320,
        fps=15,
        duration_ms=400,
        props={"label": "BESPOKE"},
        output_mode="mp4",
    )
    assert res["ok"] is True, res
    data = res["data"]
    assert data["output_mode"] == "mp4"
    assert data["frame_count"] == 6
    assert data["size_bytes"] > 1000
    assert Path(data["artifact_path"]).exists()
    assert "Inter" in data["bundled_fonts"]
    assert res.get("next")

