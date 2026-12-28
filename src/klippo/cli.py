"""Minimal Klippo CLI (`klippo doctor --json`, `klippo render <project_dir>`)."""

from __future__ import annotations

import argparse
import json
import sys

from klippo import __version__
from klippo.envelope import from_exception, ok_response
from klippo.media import system_doctor
from klippo.render import render_video


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="klippo", description="Klippo video editing CLI")
    parser.add_argument("--version", action="version", version=f"klippo {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Check environment readiness")
    p_doc.add_argument("--json", action="store_true", help="Output JSON")

    p_ren = sub.add_parser("render", help="Render a project directory to MP4")
    p_ren.add_argument("project_dir", help="Path to Klippo project directory")
    p_ren.add_argument("--output", dest="output_path", default=None, help="Output MP4 path")
    p_ren.add_argument("--profile", choices=("draft", "final"), default="final")
    p_ren.add_argument("--target-lufs", type=float, default=-14.0)
    p_ren.add_argument("--render-mode", choices=("ffmpeg", "unified"), default="ffmpeg")

    args = parser.parse_args(argv)
    try:
        if args.command == "doctor":
            info = system_doctor()
            if args.json:
                print(json.dumps(ok_response(info, "Doctor complete."), indent=2))
            else:
                ff = info["ffmpeg"]
                print(f"Python:  {info['python_version']}")
                print(f"OS:      {info['os']}")
                print(f"RAM:     {info['ram_gb']} GB")
                print(f"Disk:    {info['free_disk_gb']} GB free")
                print(f"FFmpeg:  {ff['version'] or 'NOT FOUND'}")
                print(f"Filters: {ff['filters']}")
                print(f"Profile: {info['recommended_profile']}")
            return 0

        if args.command == "render":
            res = render_video(
                args.project_dir,
                output_path=args.output_path,
                profile=args.profile,
                target_lufs=args.target_lufs,
                render_mode=args.render_mode,
            )
            print(json.dumps(ok_response(res, f"Rendered {res['artifact_path']}"), indent=2))
            return 0
    except Exception as exc:
        print(json.dumps(from_exception(exc), indent=2), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
