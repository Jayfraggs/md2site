"""Merge stress-report JSON artifacts into a Markdown summary table (Prompt 21 Task 6)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any


def load_reports(paths: list[Path]) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    for path in sorted(paths):
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            reports.append({"source": path.name, "data": data})
    return reports


def _format_budget(budget: Any) -> str:
    if isinstance(budget, dict) and "max_secs" in budget:
        return f"<= {float(budget['max_secs']):.1f}s"
    return "-"


def render_markdown(reports: list[dict[str, Any]]) -> str:
    lines: list[str] = [
        "# md2site Stress Suite Report",
        "",
    ]
    if not reports:
        lines.append("_No stress-report JSON files found._")
        lines.append("")
        return "\n".join(lines)

    for item in reports:
        src = item["source"]
        data = item["data"]
        measurements = (
            data.get("measurements", {})
            if isinstance(data, dict) and "measurements" in data
            else data
        )
        if not isinstance(measurements, dict) or not measurements:
            lines.append(f"## Report: `{src}` (empty)")
            lines.append("")
            continue

        lines.append(f"## Report: `{src}`")
        lines.append("")
        lines.extend(
            [
                "| Case | Params | Wall (s) | Budget | Peak RSS (MB) | Output (bytes) | Status |",
                "|---|---|---:|---:|---:|---:|---|",
            ]
        )
        status_counts: dict[str, int] = {}
        for key in sorted(measurements):
            m = measurements[key]
            if not isinstance(m, dict):
                continue
            status = str(m.get("status", "PASS" if m.get("rc", 0) == 0 else "WARN"))
            status_counts[status] = status_counts.get(status, 0) + 1
            params = str(m.get("params") or m.get("pages") or "-")
            budget = _format_budget(m.get("budget"))
            lines.append(
                f"| `{key}` | {params} | "
                f"{float(m.get('secs', 0.0)):.3f} | "
                f"{budget} | "
                f"{float(m.get('peak_rss_mb', 0.0)):.1f} | "
                f"{int(m.get('out_bytes', 0)):,} | {status} |"
            )
        lines.append("")

        counts = data.get("counts") if isinstance(data, dict) else None
        if counts:
            lines.append(
                f"**Summary:** passed={counts.get('passed', 0)}, "
                f"xfailed={counts.get('xfailed', 0)}, "
                f"skipped={counts.get('skipped', 0)}, "
                f"failed={counts.get('failed', 0)}"
            )
            lines.append("")
        elif status_counts:
            summary_parts = ", ".join(f"{k}={v}" for k, v in sorted(status_counts.items()))
            lines.append(f"**Summary:** {summary_parts}")
            lines.append("")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render stress-report JSON into Markdown.")
    parser.add_argument(
        "inputs",
        nargs="*",
        type=Path,
        default=[Path("tests/stress/stress-report.json")],
        help="Input stress-report JSON file paths.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("stress-report.md"),
        help="Output Markdown summary path.",
    )
    args = parser.parse_args(argv)

    reports = load_reports(args.inputs)
    md = render_markdown(reports)
    args.out.write_text(md, encoding="utf-8")

    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with Path(step_summary).open("a", encoding="utf-8") as fh:
            fh.write(md)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
