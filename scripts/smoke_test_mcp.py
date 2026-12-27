#!/usr/bin/env python3
"""End-to-end MCP stdio smoke test for Klippo Phase 0 + Vertical Slice Phase 1.

Spawns ``klippo-mcp`` via the official Python ``mcp`` stdio client, validates
every tool schema, generates a synthetic 5-second 16:9 test MP4 with audio via
FFmpeg, runs the full editing/undo/redo/render/QA workflow through MCP, and
verifies the final MP4 with ``ffprobe``.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_TOOLS = {
    "klippo_system_doctor",
    "klippo_media_probe",
    "klippo_project_create",
    "klippo_media_import",
    "klippo_timeline_get",
    "klippo_timeline_apply_ops",
    "klippo_history_undo",
    "klippo_history_redo",
    "klippo_render_video",
    "klippo_qa_inspect",
    "klippo_job_status",
    "klippo_job_cancel",
    "klippo_transcribe_start",
    "klippo_transcribe_read",
    "klippo_intel_detect_silences",
    "klippo_intel_plan_cleanup",
    "klippo_captions_generate",
    "klippo_style_list",
    "klippo_style_apply",
    "klippo_style_analyze_reference",
    "klippo_memory_get",
    "klippo_memory_update",
    "klippo_audio_synth_sfx",
    "klippo_audio_catalog",
    "klippo_audio_measure_lufs",
    "klippo_graphics_render_template",
    "klippo_depth_segment",
    "klippo_export_interchange",
    "klippo_studio_open",
    "klippo_sources_list",
    "klippo_sources_search",
    "klippo_sources_download",
    "klippo_auto_edit",
}


def generate_synthetic_clip(out_path: Path) -> None:
    """Create a 5-second 16:9 synthetic talking-head-style MP4 with a 440 Hz tone."""
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=1280x720:rate=30:duration=5",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:sample_rate=48000:duration=5",
        "-vf",
        "drawbox=x=490:y=160:w=300:h=360:color=0x223344@0.65:t=fill,"
        "drawbox=x=540:y=200:w=200:h=200:color=0xe0b694@0.9:t=fill",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-shortest",
        str(out_path),
    ]
    subprocess.run(cmd, check=True)


def parse_tool_result(result: Any, tool_name: str) -> dict[str, Any]:
    """Extract the Klippo JSON envelope from an MCP CallToolResult."""
    assert not getattr(result, "isError", False), f"{tool_name} returned isError=True: {result}"

    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict) and "ok" in structured:
        payload = structured
    elif isinstance(structured, dict) and "result" in structured and isinstance(structured["result"], dict):
        payload = structured["result"]
    else:
        content = getattr(result, "content", [])
        assert content, f"{tool_name} returned empty content"
        text = getattr(content[0], "text", "")
        payload = json.loads(text)

    assert payload.get("ok") is True, f"{tool_name} failed: {json.dumps(payload, indent=2)}"
    for key in ("ok", "data", "summary", "warnings"):
        assert key in payload, f"{tool_name} missing envelope key '{key}'"
    return payload


def ffprobe_verify(video_path: Path, expected_w: int, expected_h: int, expected_ms: int) -> dict[str, Any]:
    """Probe the rendered MP4 and assert codec, pixel format, resolution, and duration."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
    info = json.loads(proc.stdout)
    streams = info.get("streams", [])
    vstreams = [s for s in streams if s.get("codec_type") == "video"]
    astreams = [s for s in streams if s.get("codec_type") == "audio"]

    assert vstreams, "No video stream found in rendered MP4"
    assert astreams, "No audio stream found in rendered MP4"

    vs = vstreams[0]
    a_s = astreams[0]
    assert vs.get("codec_name") == "h264", f"Expected h264, got {vs.get('codec_name')}"
    assert vs.get("pix_fmt") == "yuv420p", f"Expected yuv420p, got {vs.get('pix_fmt')}"
    assert int(vs.get("width", 0)) == expected_w, f"Expected width {expected_w}, got {vs.get('width')}"
    assert int(vs.get("height", 0)) == expected_h, f"Expected height {expected_h}, got {vs.get('height')}"
    assert a_s.get("codec_name") == "aac", f"Expected aac audio, got {a_s.get('codec_name')}"

    actual_ms = int(round(float(info["format"]["duration"]) * 1000))
    assert abs(actual_ms - expected_ms) <= 300, (
        f"Duration mismatch: expected ~{expected_ms}ms, got {actual_ms}ms"
    )
    return {
        "video_codec": vs["codec_name"],
        "pix_fmt": vs["pix_fmt"],
        "width": int(vs["width"]),
        "height": int(vs["height"]),
        "audio_codec": a_s["codec_name"],
        "duration_ms": actual_ms,
    }


async def run_smoke_test() -> None:
    server_params = StdioServerParameters(
        command="uv",
        args=["run", "--directory", str(REPO_ROOT), "klippo-mcp"],
    )

    with tempfile.TemporaryDirectory(prefix="klippo_smoke_") as tmp:
        tmp_dir = Path(tmp)
        source_mp4 = tmp_dir / "synthetic_source.mp4"
        project_dir = tmp_dir / "demo_project"

        print(f"[1/9] Generating synthetic 5s 16:9 test clip -> {source_mp4}")
        generate_synthetic_clip(source_mp4)
        assert source_mp4.exists() and source_mp4.stat().st_size > 0

        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                # 2. List & validate tool schemas
                tools_resp = await session.list_tools()
                tools_by_name = {t.name: t for t in tools_resp.tools}
                missing = EXPECTED_TOOLS - set(tools_by_name)
                assert not missing, f"Missing expected MCP tools: {sorted(missing)}"
                for name in sorted(EXPECTED_TOOLS):
                    schema = getattr(tools_by_name[name], "inputSchema", None)
                    assert isinstance(schema, dict) and schema.get("type") == "object", (
                        f"Tool {name} has invalid inputSchema: {schema}"
                    )
                print(f"[2/9] Discovered {len(tools_by_name)} tools: {sorted(tools_by_name)}")

                # 3. klippo_system_doctor
                doc = parse_tool_result(
                    await session.call_tool("klippo_system_doctor", {}),
                    "klippo_system_doctor",
                )
                assert doc["data"]["ffmpeg"]["found"] is True
                print(f"[3/9] Doctor OK: {doc['summary']}")

                # 4. klippo_project_create
                proj = parse_tool_result(
                    await session.call_tool(
                        "klippo_project_create",
                        {
                            "project_dir": str(project_dir),
                            "name": "Smoke Test Short",
                            "aspect_ratio": "9:16",
                            "fps": 30.0,
                        },
                    ),
                    "klippo_project_create",
                )
                assert proj["revision"] == 0
                print(f"[4/9] Project created: {proj['summary']}")

                # 5. klippo_media_import
                imp = parse_tool_result(
                    await session.call_tool(
                        "klippo_media_import",
                        {
                            "project_dir": str(project_dir),
                            "source_path": str(source_mp4),
                            "mode": "reference",
                            "role": "primary",
                        },
                    ),
                    "klippo_media_import",
                )
                asset_id = imp["data"]["asset_id"]
                assert imp["data"]["has_audio"] is True
                assert imp["revision"] == 1
                print(f"[5/9] Imported {asset_id}: {imp['summary']}")

                # 6. klippo_timeline_apply_ops (add + trim + captions + color grade)
                applied = parse_tool_result(
                    await session.call_tool(
                        "klippo_timeline_apply_ops",
                        {
                            "project_dir": str(project_dir),
                            "summary": "Add trimmed clip with captions and color grade",
                            "ops": [
                                {
                                    "op": "add_clip",
                                    "clip_id": "clp_main",
                                    "asset_id": asset_id,
                                    "src_in_ms": 0,
                                    "src_out_ms": 5000,
                                },
                                {
                                    "op": "trim_clip",
                                    "clip_id": "clp_main",
                                    "src_in_ms": 500,
                                    "src_out_ms": 4000,
                                },
                                {
                                    "op": "add_caption_block",
                                    "tl_start_ms": 200,
                                    "tl_end_ms": 3000,
                                    "text": "Klippo vertical slice",
                                },
                                {
                                    "op": "set_color_grade",
                                    "clip_id": "clp_main",
                                    "preset": "neutral_punch",
                                    "contrast": 1.08,
                                    "saturation": 1.12,
                                    "brightness": 0.02,
                                },
                            ],
                        },
                    ),
                    "klippo_timeline_apply_ops",
                )
                assert applied["revision"] == 2
                assert applied["data"]["duration_ms"] == 3500
                print(f"[6/9] Timeline ops applied: {applied['summary']}")

                # 7. Undo / Redo round-trip
                undone = parse_tool_result(
                    await session.call_tool(
                        "klippo_history_undo",
                        {"project_dir": str(project_dir), "steps": 1},
                    ),
                    "klippo_history_undo",
                )
                assert undone["revision"] == 1
                assert undone["data"]["duration_ms"] == 0

                redone = parse_tool_result(
                    await session.call_tool(
                        "klippo_history_redo",
                        {"project_dir": str(project_dir), "steps": 1},
                    ),
                    "klippo_history_redo",
                )
                assert redone["revision"] == 2
                assert redone["data"]["duration_ms"] == 3500
                print(f"[7/9] Undo/Redo OK: rev 2 -> {undone['revision']} -> {redone['revision']}")

                # 8. klippo_render_video (draft 540x960)
                rendered = parse_tool_result(
                    await session.call_tool(
                        "klippo_render_video",
                        {
                            "project_dir": str(project_dir),
                            "profile": "draft",
                            "target_lufs": -14.0,
                        },
                    ),
                    "klippo_render_video",
                )
                output_mp4 = Path(rendered["data"]["artifact_path"])
                assert output_mp4.exists() and output_mp4.stat().st_size > 0
                probe_info = ffprobe_verify(output_mp4, expected_w=540, expected_h=960, expected_ms=3500)
                print(f"[8/9] Render & ffprobe OK: {rendered['summary']} | {probe_info}")

                # 9. klippo_qa_inspect
                qa = parse_tool_result(
                    await session.call_tool(
                        "klippo_qa_inspect",
                        {"project_dir": str(project_dir)},
                    ),
                    "klippo_qa_inspect",
                )
                assert qa["data"]["frames"], "QA inspect returned no extracted frames"
                failed = [c for c in qa["data"]["checks"] if c["status"] == "fail"]
                assert not failed, f"QA inspect had failing checks: {failed}"
                print(f"[9/9] QA OK: {qa['summary']}")

    print("SMOKE_TEST_PASSED")


if __name__ == "__main__":
    try:
        asyncio.run(run_smoke_test())
    except Exception as exc:
        print(f"SMOKE_TEST_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
