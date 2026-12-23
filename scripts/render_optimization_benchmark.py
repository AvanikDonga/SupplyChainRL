"""Render a dependency-free SVG of measured optimizer latency ratios."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from statistics import median
from xml.sax.saxutils import escape


def render(report: dict) -> str:
    """Use raw samples to verify and plot the reported median ratios."""
    workers = report["parallel_workers"]
    if (not isinstance(workers, list) or not 1 <= len(workers) <= 4
            or any(type(w) is not int or not 2 <= w <= 64 for w in workers)):
        raise ValueError("invalid parallel worker counts")
    names = ["python", "rust_1", *(f"rust_{w}" for w in workers)]
    if len(names) != len(set(names)):
        raise ValueError("duplicate backends")
    profiles = report["profiles"]
    if not profiles or report["schema_version"] != 1:
        raise ValueError("unsupported or empty benchmark report")
    entries = []
    for profile, result in profiles.items():
        if result["exact_report_parity"] is not True or set(result["metrics"]) != set(names):
            raise ValueError("incomplete or non-parity benchmark results")
        metrics = result["metrics"]
        baseline = metrics["python"]["median_ns"]
        rows = []
        for name in names:
            m = metrics[name]
            samples = m["samples_ns"]
            if (len(samples) != report["repeats"] or not samples
                    or any(type(n) is not int or n <= 0 for n in samples)
                    or median(samples) != m["median_ns"]):
                raise ValueError("invalid timing samples or median")
            ratio = baseline / m["median_ns"]
            if not math.isclose(ratio, m["python_to_backend_ratio"], rel_tol=1e-12):
                raise ValueError("inconsistent reported ratio")
            rows.append((name, ratio))
        entries.append((profile, rows))
    width, left, chart_width = 850, 220, 520
    block = 42 + len(names) * 27
    height = 115 + len(entries) * block + 38
    upper = max(2, math.ceil(max(v for _, rows in entries for _, v in rows)))
    scale = chart_width / upper
    palette = ["#64748b", "#0e7490", "#0f766e", "#2563eb", "#7c3aed"]
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title description">',
        '<title id="title">Inventory target search: Python-to-backend median latency ratio</title>',
        '<desc id="description">Horizontal bars compare the reported duration of Python and each Rust worker configuration across synthetic workloads. Higher ratios indicate shorter backend latency.</desc>',
        f'<rect width="{width}" height="{height}" rx="12" fill="#ffffff"/>',
        '<g font-family="system-ui, sans-serif" fill="#172033">',
        '<text x="30" y="35" font-size="23" font-weight="700">Inventory optimization benchmark</text>',
        '<text x="30" y="60" font-size="14">Python median / backend median · Higher is faster · Python = 1.00×</text>',
    ]
    chart_top = 93
    chart_bottom = 93 + len(entries) * block - 8
    for tick in range(5):
        value = tick * upper / 4
        x = left + value * scale
        svg.append(f'<line x1="{x:.2f}" y1="{chart_top}" x2="{x:.2f}" y2="{chart_bottom}" stroke="#dbe3ec" stroke-width="1"/>')
        svg.append(f'<text x="{x:.2f}" y="85" text-anchor="middle" font-size="12" fill="#475569">{value:g}×</text>')
    x = left + scale
    svg.append(f'<line x1="{x:.2f}" y1="{chart_top}" x2="{x:.2f}" y2="{chart_bottom}" stroke="#64748b" stroke-dasharray="4 4"/>')
    for i, (profile, rows) in enumerate(entries):
        top = chart_top + i * block
        svg.append(f'<text x="30" y="{top + 17}" font-size="16" font-weight="700">{escape(profile.title())}</text>')
        for j, (name, value) in enumerate(rows):
            y = top + 26 + j * 27
            label = "Python" if name == "python" else f"Rust · {name.split('_')[1]} worker(s)"
            bar_width = value * scale
            svg.extend([
                f'<text x="{left - 12}" y="{y + 15}" font-size="13" text-anchor="end">{escape(label)}</text>',
                f'<rect x="{left}" y="{y}" width="{bar_width:.2f}" height="18" rx="3" fill="{palette[j % len(palette)]}"/>',
                f'<text x="{left + bar_width + 7:.2f}" y="{y + 14}" font-size="13" font-weight="600">{value:.2f}×</text>',
            ])
    env = report["environment"]
    foot = (f'{env["os"]} {env["architecture"]} · {env["logical_cpu_count"]} logical CPUs · '
            f'{report["repeats"]} measured repeats per configuration · Synthetic workloads')
    svg.append(f'<text x="30" y="{height - 22}" font-size="12" fill="#475569">{escape(foot)}</text>')
    svg.extend(["</g>", "</svg>"])
    return "\n".join(svg) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        svg = render(json.loads(args.report.read_text(encoding="utf-8")))
        args.output.write_text(svg, encoding="utf-8")
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
