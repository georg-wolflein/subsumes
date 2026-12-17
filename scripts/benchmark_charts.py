#!/usr/bin/env python3
"""Generate README benchmark SVGs and dynamic README sections from comparison.json.

Reads a ``comparison.json`` file (from a local path or URL), writes light and dark
transparent-background SVGs showing a survival/CDF curve of tasks solved correctly over
time alongside each checker's wrong-verdict rate, and updates the marker-delimited
benchmark sections in ``README.md``.
"""

import argparse
import json
import math
import re
import sys
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Literal, Self, assert_never

BENCHMARK_REPO = "https://github.com/georg-wolflein/subsumes-benchmark"
DEFAULT_SOURCE = (
    "https://raw.githubusercontent.com/georg-wolflein/subsumes-benchmark/"
    "main/comparison/comparison.json"
)
DEFAULT_OUT = Path("assets")
DEFAULT_README = Path("README.md")
HERO_NAME = "subsumes"
HERO_PYTHON_NAME = "subsumes-python"
THOUSANDTHS = 1000
CALLOUT_PERCENT = 90

# Short display labels so the right label column of the SVG stays compact.
SHORT_LABELS: Mapping[str, str] = {
    "confluent": "Confluent",
}

# Language-binding duplicates omitted from the SVG curve (still shown in the results table).
CHART_EXCLUDED_RUNS: frozenset[str] = frozenset({"subsumes-python", "jsoncompat-python"})

type Appearance = Literal["light", "dark"]
type Unit = Literal["us", "ms", "s"]

FONT_FAMILY = "ui-monospace, 'SFMono-Regular', Menlo, Monaco, Consolas, monospace"

X_MIN_SECONDS = 1e-5
X_MAX_SECONDS = 10.0
X_TICKS: Sequence[tuple[float, str]] = (
    (1e-5, "10µs"),
    (1e-4, "100µs"),
    (1e-3, "1ms"),
    (1e-2, "10ms"),
    (1e-1, "100ms"),
    (1.0, "1s"),
    (10.0, "10s"),
)
Y_TICKS: Sequence[int] = (0, 25, 50, 75, 100)


@dataclass(frozen=True)
class Theme:
    """Colors for one README appearance."""

    appearance: Appearance
    filename: str
    accent: str
    accent_soft: str
    ink: str
    sub: str
    muted: str
    grid: str
    grid_strong: str
    wrong_text: str
    checker_colors: Mapping[str, str]
    fallback_colors: Sequence[str]

    def color_for(self, name: str, fallback_index: int) -> str:
        """Return the stroke color for ``name``."""
        if name == HERO_NAME:
            return self.accent
        if name in self.checker_colors:
            return self.checker_colors[name]
        return self.fallback_colors[fallback_index % len(self.fallback_colors)]


LIGHT = Theme(
    appearance="light",
    filename="benchmark-light.svg",
    accent="#0f8a5f",
    accent_soft="rgba(15, 138, 95, 0.08)",
    ink="#1f2328",
    sub="#59636e",
    muted="#818b98",
    grid="rgba(31, 35, 40, 0.09)",
    grid_strong="rgba(31, 35, 40, 0.22)",
    wrong_text="#cf222e",
    checker_colors={
        "rwg": "#c2852c",
        "jsoncompat": "#5b7c99",
        "confluent": "#8b6fa8",
        "jsonsubschema": "#8c959f",
    },
    fallback_colors=("#5b7c99", "#c2852c", "#8b6fa8", "#8c959f", "#5e8c87"),
)

DARK = Theme(
    appearance="dark",
    filename="benchmark-dark.svg",
    accent="#22c58b",
    accent_soft="rgba(34, 197, 139, 0.065)",
    ink="#e6edf3",
    sub="#8b949e",
    muted="#6e7681",
    grid="rgba(240, 246, 252, 0.10)",
    grid_strong="rgba(240, 246, 252, 0.24)",
    wrong_text="#f85149",
    checker_colors={
        "rwg": "#d9a24c",
        "jsoncompat": "#7aa2c4",
        "confluent": "#a88bc7",
        "jsonsubschema": "#6e7681",
    },
    fallback_colors=("#7aa2c4", "#d9a24c", "#a88bc7", "#6e7681", "#76ada7"),
)

THEMES: Sequence[Theme] = (LIGHT, DARK)


@dataclass(frozen=True)
class Outcomes:
    """Task outcome counts from one checker run."""

    correct: int
    wrong_no: int
    wrong_yes: int
    no_answer: int
    timeout: int

    @property
    def wrong(self) -> int:
        """Total incorrect verdicts (false yes plus false no)."""
        return self.wrong_no + self.wrong_yes

    @classmethod
    def from_json(cls, raw: Mapping[str, object]) -> Self:
        """Parse outcome counts from a JSON mapping."""
        return cls(
            correct=_as_int(raw["correct"]),
            wrong_no=_as_int(raw["wrong_no"]),
            wrong_yes=_as_int(raw["wrong_yes"]),
            no_answer=_as_int(raw["no_answer"]),
            timeout=_as_int(raw["timeout"]),
        )


@dataclass(frozen=True)
class CheckerRun:
    """One checker's summary in ``comparison.json``."""

    name: str
    label: str
    full_label: str
    variant: str | None
    version: str
    homepage: str | None
    outcomes: Outcomes
    seconds_to_solve: Sequence[float]

    @property
    def is_hero(self) -> bool:
        """Whether this run is the featured checker."""
        return self.name == HERO_NAME

    @property
    def is_subsumes(self) -> bool:
        """Whether this run is any variant of subsumes."""
        return self.full_label == HERO_NAME

    @property
    def table_name(self) -> str:
        """Display name for the Markdown results table."""
        if self.variant is not None:
            return f"{self.full_label} ({self.variant})"
        return self.full_label

    def time_at_percent(self, percent: int) -> float | None:
        """Return the seconds needed to solve ``percent``% of labelled tasks, or None."""
        index = percent * (THOUSANDTHS // 100) - 1
        if 0 <= index < len(self.seconds_to_solve):
            return self.seconds_to_solve[index]
        return None

    @classmethod
    def from_json(cls, raw: Mapping[str, object]) -> Self:
        """Parse a single checker run from a JSON mapping."""
        name = _as_str(raw["name"])
        checker = _as_mapping(raw["checker"])
        full_label = _as_str(checker["label"])
        label = SHORT_LABELS.get(name, full_label)
        raw_variant = checker.get("variant")
        variant = _as_str(raw_variant) if raw_variant is not None else None
        raw_homepage = checker.get("homepage")
        homepage = _as_str(raw_homepage) if raw_homepage is not None else None
        raw_times = raw["seconds_to_solve"]
        if not isinstance(raw_times, list):
            raise TypeError("seconds_to_solve must be a list")
        times = tuple(_as_float(item) for item in raw_times)
        return cls(
            name=name,
            label=label,
            full_label=full_label,
            variant=variant,
            version=_as_str(checker["version"]),
            homepage=homepage,
            outcomes=Outcomes.from_json(_as_mapping(raw["outcomes"])),
            seconds_to_solve=times,
        )


@dataclass(frozen=True)
class Comparison:
    """Parsed subset of ``comparison.json`` needed for the README chart and text."""

    corpus: str
    labelled_tasks: int
    runs: Sequence[CheckerRun]

    @property
    def chart_runs(self) -> Sequence[CheckerRun]:
        """Runs included as curves in the benchmark SVG."""
        return tuple(run for run in self.runs if run.name not in CHART_EXCLUDED_RUNS)

    @property
    def hero(self) -> CheckerRun:
        """Return the featured checker run."""
        for run in self.runs:
            if run.is_hero:
                return run
        raise ValueError(f"missing {HERO_NAME!r} run in comparison.json")

    def run_by_name(self, name: str) -> CheckerRun | None:
        """Return the run matching ``name``, or None if absent."""
        for run in self.runs:
            if run.name == name:
                return run
        return None

    @classmethod
    def from_json(cls, raw: Mapping[str, object]) -> Self:
        """Parse a comparison summary from a JSON mapping."""
        raw_runs = raw["runs"]
        if not isinstance(raw_runs, list):
            raise TypeError("runs must be a list")
        runs = tuple(CheckerRun.from_json(_as_mapping(item)) for item in raw_runs)
        return cls(
            corpus=_as_str(raw["corpus"]),
            labelled_tasks=_as_int(raw["labelled_tasks"]),
            runs=runs,
        )

    @classmethod
    def load(cls, source: str) -> Self:
        """Load ``comparison.json`` from an HTTP(S) URL or a local file path."""
        if source.startswith(("http://", "https://")):
            with urllib.request.urlopen(source) as response:
                text = response.read().decode("utf-8")
        else:
            text = Path(source).read_text(encoding="utf-8")
        return cls.from_json(_as_mapping(json.loads(text)))


def _as_mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise TypeError(f"expected object, got {type(value).__name__}")
    return value


def _as_str(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError(f"expected string, got {type(value).__name__}")
    return value


def _as_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"expected int, got {type(value).__name__}")
    return value


def _as_float(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"expected number, got {type(value).__name__}")
    return float(value)


def _choose_unit(seconds: float) -> Unit:
    if seconds < 1e-3:
        return "us"
    if seconds < 1.0:
        return "ms"
    return "s"


def _scale_to_unit(seconds: float, unit: Unit) -> float:
    match unit:
        case "us":
            return seconds * 1e6
        case "ms":
            return seconds * 1e3
        case "s":
            return seconds
        case _:
            assert_never(unit)


def _unit_suffix(unit: Unit) -> str:
    match unit:
        case "us":
            return "µs"
        case "ms":
            return "ms"
        case "s":
            return "s"
        case _:
            assert_never(unit)


def _format_duration(seconds: float) -> str:
    unit = _choose_unit(seconds)
    scaled = _scale_to_unit(seconds, unit)
    suffix = _unit_suffix(unit)
    if scaled >= 100:
        return f"{scaled:.0f} {suffix}"
    return f"{scaled:.1f} {suffix}"


def _format_percent(count: int, total: int, *, zero_decimal: bool = False) -> str:
    pct = 100.0 * count / total if total else 0.0
    if count == 0 and not zero_decimal:
        return "0%"
    return f"{pct:.1f}%"


def _accuracy_order(runs: Sequence[CheckerRun]) -> Sequence[CheckerRun]:
    return tuple(
        sorted(
            runs,
            key=lambda r: (
                -r.outcomes.correct,
                r.outcomes.wrong,
                r.time_at_percent(50) if r.time_at_percent(50) is not None else float("inf"),
                r.table_name.casefold(),
            ),
        )
    )


def _build_description(comparison: Comparison, runs: Sequence[CheckerRun]) -> str:
    parts: list[str] = []
    for run in runs:
        corr = _format_percent(run.outcomes.correct, comparison.labelled_tasks)
        wrong = _format_percent(run.outcomes.wrong, comparison.labelled_tasks)
        p50 = run.time_at_percent(50)
        p90 = run.time_at_percent(90)
        timing: list[str] = []
        if p50 is not None:
            timing.append(f"50% in {_format_duration(p50)}")
        if p90 is not None:
            timing.append(f"90% in {_format_duration(p90)}")
        timing_suffix = f" ({', '.join(timing)})" if timing else ""
        parts.append(f"{run.label}: {corr} correct, {wrong} wrong{timing_suffix}")
    return (
        f"Benchmark on subsumes-benchmark {comparison.corpus} "
        f"({comparison.labelled_tasks:,} labelled tasks). "
        f"Tasks solved correctly over time: {'; '.join(parts)}."
    )


def _map_x(seconds: float, plot_w: float) -> float:
    log_min = math.log10(X_MIN_SECONDS)
    log_max = math.log10(X_MAX_SECONDS)
    clamped = max(X_MIN_SECONDS, min(X_MAX_SECONDS, seconds))
    return (math.log10(clamped) - log_min) / (log_max - log_min) * plot_w


def _map_y(percent: float, plot_h: float) -> float:
    return plot_h * (1.0 - percent / 100.0)


def _build_curve_path(
    times: Sequence[float],
    plot_w: float,
    plot_h: float,
    end_percent: float,
) -> str:
    points: list[tuple[float, float]] = []
    if times:
        first_x = _map_x(times[0], plot_w)
        if first_x > 0.0:
            points.append((0.0, plot_h))
            points.append((first_x, plot_h))
        last_px = -10.0
        last_py = -10.0
        last_idx = len(times) - 1
        for idx, seconds in enumerate(times):
            percent = 100.0 * (idx + 1) / THOUSANDTHS
            px = _map_x(seconds, plot_w)
            py = _map_y(percent, plot_h)
            if abs(px - last_px) >= 1.2 or abs(py - last_py) >= 1.0 or idx == last_idx:
                points.append((px, py))
                last_px, last_py = px, py
        end_y = _map_y(end_percent, plot_h)
        if points[-1][0] < plot_w:
            points.append((plot_w, end_y))
    if not points:
        return f"M0.0,{plot_h:.1f} L{plot_w:.1f},{plot_h:.1f}"
    commands = [f"M{points[0][0]:.1f},{points[0][1]:.1f}"]
    commands.extend(f"L{x:.1f},{y:.1f}" for x, y in points[1:])
    return " ".join(commands)


def _resolve_label_ys(
    raw_ys: Sequence[float],
    min_gap: float,
    y_min: float,
    y_max: float,
) -> Sequence[float]:
    ys = list(raw_ys)
    for _ in range(40):
        moved = False
        for idx in range(len(ys) - 1):
            gap = ys[idx + 1] - ys[idx]
            if gap < min_gap:
                shift = (min_gap - gap) / 2.0
                ys[idx] -= shift
                ys[idx + 1] += shift
                moved = True
        if ys and ys[0] < y_min:
            ys[0] = y_min
        if ys and ys[-1] > y_max:
            ys[-1] = y_max
        if not moved:
            break
    return tuple(ys)


def render_svg(comparison: Comparison, theme: Theme) -> str:
    """Render the CDF + soundness benchmark SVG for ``theme``."""
    width = 680
    height = 250
    plot_x = 46.0
    plot_y = 26.0
    plot_w = 372.0
    plot_h = 184.0

    runs = _accuracy_order(comparison.chart_runs)
    total = comparison.labelled_tasks
    title = f"subsumes benchmark ({comparison.corpus})"
    desc = _build_description(comparison, runs)

    color_by_name = {run.name: theme.color_for(run.name, idx) for idx, run in enumerate(runs)}

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'role="img" aria-labelledby="title desc">',
        f'  <title id="title">{escape(title)}</title>',
        f'  <desc id="desc">{escape(desc)}</desc>',
        f'  <g font-family="{FONT_FAMILY}">',
        f'    <text x="{plot_x:.0f}" y="14" font-size="10.5" font-weight="600" '
        f'fill="{theme.sub}">Tasks solved correctly over time — {total:,} labelled tasks '
        f"({escape(comparison.corpus)})</text>",
        f'    <g transform="translate({plot_x:.0f}, {plot_y:.0f})">',
        f'      <g stroke="{theme.grid}" stroke-width="1" aria-hidden="true">',
    ]

    for y_tick in Y_TICKS:
        y = _map_y(float(y_tick), plot_h)
        lines.append(f'        <line x1="0" y1="{y:.1f}" x2="{plot_w:.1f}" y2="{y:.1f}"/>')
    for seconds, _ in X_TICKS:
        x = _map_x(seconds, plot_w)
        lines.append(f'        <line x1="{x:.1f}" y1="0" x2="{x:.1f}" y2="{plot_h:.1f}"/>')
    lines.append("      </g>")

    lines.append(
        f'      <line x1="0" y1="{plot_h:.1f}" x2="{plot_w:.1f}" y2="{plot_h:.1f}" '
        f'stroke="{theme.grid_strong}" stroke-width="1" aria-hidden="true"/>'
    )

    lines.append(
        f'      <g font-size="9.5" fill="{theme.muted}" text-anchor="end" aria-hidden="true">'
    )
    for y_tick in Y_TICKS:
        y = _map_y(float(y_tick), plot_h) + 3.2
        lines.append(f'        <text x="-8" y="{y:.1f}">{y_tick}%</text>')
    lines.append("      </g>")

    lines.append(
        f'      <g font-size="9.5" fill="{theme.muted}" text-anchor="middle" aria-hidden="true">'
    )
    for seconds, tick_label in X_TICKS:
        x = _map_x(seconds, plot_w)
        lines.append(f'        <text x="{x:.1f}" y="{plot_h + 15:.1f}">{escape(tick_label)}</text>')
    lines.append("      </g>")
    lines.append(
        f'      <text x="{plot_w / 2:.1f}" y="{plot_h + 30:.1f}" font-size="9.5" '
        f'fill="{theme.muted}" text-anchor="middle" aria-hidden="true">'
        f"time per task (log scale) · up and left is better</text>"
    )

    # Draw non-hero curves first so the hero curve stays crisp on top.
    draw_order = [run for run in reversed(runs) if not run.is_hero] + [
        run for run in runs if run.is_hero
    ]
    for run in draw_order:
        color = color_by_name[run.name]
        end_pct = 100.0 * run.outcomes.correct / total if total else 0.0
        stroke_w = "2.6" if run.is_hero else "1.6"
        opacity = "1" if run.is_hero else "0.85"
        path_d = _build_curve_path(run.seconds_to_solve, plot_w, plot_h, end_pct)
        if run.is_hero:
            area_d = f"{path_d} L{plot_w:.1f},{plot_h:.1f} L0.0,{plot_h:.1f} Z"
            lines.append(f'      <path d="{area_d}" fill="{theme.accent_soft}" stroke="none"/>')
        lines.append(
            f'      <path d="{path_d}" fill="none" stroke="{color}" stroke-width="{stroke_w}" '
            f'stroke-linecap="round" stroke-linejoin="round" opacity="{opacity}"/>'
        )
        end_y = _map_y(end_pct, plot_h)
        radius = "3.2" if run.is_hero else "2.5"
        lines.append(
            f'      <circle cx="{plot_w:.1f}" cy="{end_y:.1f}" r="{radius}" fill="{color}"/>'
        )

    # Highlight the hero's 90% solve time on the curve when available.
    hero = next((run for run in runs if run.is_hero), None)
    if hero is not None and (callout_t := hero.time_at_percent(CALLOUT_PERCENT)) is not None:
        cx = _map_x(callout_t, plot_w)
        cy = _map_y(float(CALLOUT_PERCENT), plot_h)
        dur = _format_duration(callout_t)
        lines.append(
            f'      <line x1="{cx:.1f}" y1="{cy:.1f}" x2="{cx:.1f}" y2="{plot_h:.1f}" '
            f'stroke="{theme.accent}" stroke-width="1" stroke-dasharray="2.5 2.5" '
            f'opacity="0.45" aria-hidden="true"/>'
        )
        lines.append(
            f'      <circle cx="{cx:.1f}" cy="{cy:.1f}" r="3.2" fill="{theme.accent}" '
            f'aria-hidden="true"/>'
        )
        lines.append(
            f'      <text x="{cx - 7:.1f}" y="{cy - 6:.1f}" font-size="9.5" font-weight="600" '
            f'fill="{theme.accent}" text-anchor="end">'
            f"{CALLOUT_PERCENT}% in {escape(dur)}</text>"
        )

    # Right-side labels with vertical collision avoidance.
    raw_ys = [
        _map_y(100.0 * run.outcomes.correct / total if total else 0.0, plot_h) for run in runs
    ]
    adj_ys = _resolve_label_ys(raw_ys, min_gap=17.0, y_min=8.0, y_max=plot_h - 4.0)

    for run, raw_y, adj_y in zip(runs, raw_ys, adj_ys, strict=True):
        color = color_by_name[run.name]
        if abs(adj_y - raw_y) > 1.5:
            lines.append(
                f'      <path d="M{plot_w + 4:.1f},{raw_y:.1f} L{plot_w + 10:.1f},{adj_y:.1f}" '
                f'fill="none" stroke="{color}" stroke-width="1" opacity="0.55" aria-hidden="true"/>'
            )
        swatch_x = plot_w + 13.0
        text_x = swatch_x + 10.0
        text_y = adj_y + 3.4
        corr_str = _format_percent(run.outcomes.correct, total)
        wrong_str = _format_percent(run.outcomes.wrong, total)

        lines.append(
            f'      <rect x="{swatch_x:.1f}" y="{adj_y - 3.0:.1f}" width="6" height="6" '
            f'rx="1" fill="{color}" aria-hidden="true"/>'
        )
        if run.is_hero:
            wrong_color = theme.accent if run.outcomes.wrong == 0 else theme.wrong_text
            lines.append(
                f'      <text x="{text_x:.1f}" y="{text_y:.1f}" font-size="10" font-weight="700" '
                f'fill="{theme.ink}">{escape(run.label)} '
                f'<tspan font-weight="600">{corr_str}</tspan> '
                f'<tspan fill="{wrong_color}">· {wrong_str} wrong</tspan></text>'
            )
        else:
            wrong_color = theme.wrong_text if run.outcomes.wrong > 0 else theme.muted
            lines.append(
                f'      <text x="{text_x:.1f}" y="{text_y:.1f}" font-size="10" '
                f'fill="{theme.sub}">{escape(run.label)} {corr_str} '
                f'<tspan fill="{wrong_color}">· {wrong_str} wrong</tspan></text>'
            )

    lines.extend(["    </g>", "  </g>", "</svg>", ""])
    return "\n".join(lines)


def _bold_if(text: str, condition: bool) -> str:
    return f"**{text}**" if condition else text


def render_benchmark_caption(comparison: Comparison) -> str:
    """Render the centered caption under the README benchmark chart."""
    corpus = comparison.corpus
    if re.fullmatch(r"v\d+\.\d+\.\d+", corpus):
        version_html = (
            f'<a href="{BENCHMARK_REPO}/releases/tag/{escape(corpus)}">'
            f"<code>{escape(corpus)}</code></a>"
        )
    else:
        version_html = f"<code>{escape(corpus)}</code>"
    return (
        '<p align="center">\n'
        f'  <i>Measured on <a href="{BENCHMARK_REPO}">subsumes-benchmark</a> '
        f"({version_html}, {comparison.labelled_tasks:,} labelled "
        "draft 2020-12 schema pairs).</i>\n"
        "</p>"
    )


def render_benchmark_table(comparison: Comparison) -> str:
    """Render the Markdown comparison table for README.md."""
    runs = _accuracy_order(comparison.runs)
    total = comparison.labelled_tasks
    best_correct = max((run.outcomes.correct for run in runs), default=0)
    best_wrong = min((run.outcomes.wrong for run in runs), default=0)
    p50_values = [t for run in runs if (t := run.time_at_percent(50)) is not None]
    p90_values = [t for run in runs if (t := run.time_at_percent(90)) is not None]
    best_p50 = min(p50_values) if p50_values else None
    best_p90 = min(p90_values) if p90_values else None

    rows = [
        "| Checker | Version | Correct | Wrong | 50% within | 90% within |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for run in runs:
        if run.is_subsumes:
            checker_cell = f"**{run.table_name}**"
        elif run.homepage is not None:
            checker_cell = f"[{run.table_name}]({run.homepage})"
        else:
            checker_cell = run.table_name

        corr_cell = _bold_if(
            _format_percent(run.outcomes.correct, total, zero_decimal=True),
            run.outcomes.correct == best_correct,
        )
        wrong_cell = _bold_if(
            _format_percent(run.outcomes.wrong, total, zero_decimal=True),
            run.outcomes.wrong == best_wrong,
        )

        p50 = run.time_at_percent(50)
        p50_cell = _bold_if(_format_duration(p50), p50 == best_p50) if p50 is not None else "—"
        p90 = run.time_at_percent(90)
        p90_cell = _bold_if(_format_duration(p90), p90 == best_p90) if p90 is not None else "—"

        rows.append(
            f"| {checker_cell} | {run.version} | {corr_cell} | {wrong_cell} "
            f"| {p50_cell} | {p90_cell} |"
        )
    return "\n".join(rows)


def render_benchmark_speed(comparison: Comparison) -> str:
    """Render the speed highlight bullet from the hero runs."""
    hero = comparison.hero
    p50 = hero.time_at_percent(50)
    p90 = hero.time_at_percent(90)
    python_hero = comparison.run_by_name(HERO_PYTHON_NAME)
    py_p90 = python_hero.time_at_percent(90) if python_hero is not None else None
    if p50 is not None and p90 is not None:
        py_suffix = f" (`{_format_duration(py_p90)}` in Python)" if py_p90 is not None else ""
        return (
            f"**Fast enough to run on every commit.** Solves 50% of benchmark checks in "
            f"`{_format_duration(p50)}` and 90% in `{_format_duration(p90)}`{py_suffix}."
        )
    if p50 is not None:
        return (
            f"**Fast enough to run on every commit.** Solves 50% of benchmark checks in "
            f"`{_format_duration(p50)}`."
        )
    return "**Fast enough to run on every commit.**"


def render_benchmark_accuracy(comparison: Comparison) -> str:
    """Render the coverage/soundness highlight lead-in from the hero run."""
    hero = comparison.hero
    corr = _format_percent(hero.outcomes.correct, comparison.labelled_tasks)
    wrong = _format_percent(hero.outcomes.wrong, comparison.labelled_tasks)
    if hero.outcomes.wrong == 0:
        return (
            f"**More complete, with zero wrong answers:** decides **{corr}** of "
            f"`subsumes-benchmark` with **{wrong} incorrect verdicts**"
        )
    return (
        f"**More complete:** decides **{corr}** of `subsumes-benchmark` "
        f"({wrong} incorrect verdicts)"
    )


def replace_part(text: str, part: str, content: str, readme_path: Path) -> str:
    """Replace the text between ``<!-- <part>:start -->`` and ``<!-- <part>:end -->``."""
    stripped = content.strip("\n")
    if not stripped:
        raise ValueError(f"there is nothing to put into the part {part}")
    start, end = f"<!-- {part}:start -->", f"<!-- {part}:end -->"
    if text.count(start) != 1 or text.count(end) != 1 or text.index(end) < text.index(start):
        raise ValueError(
            f"{readme_path} must contain '{start}' and '{end}' once each, in that order"
        )
    before, rest = text.split(start)
    old, after = rest.split(end)
    if old.startswith("\n"):
        replacement = f"\n\n{stripped}\n\n"
    elif "\n" in stripped:
        raise ValueError(f"the part {part} stands within a line, and multi-line content was given")
    else:
        replacement = stripped
    return f"{before}{start}{replacement}{end}{after}"


def render_readme(readme_text: str, comparison: Comparison, readme_path: Path) -> str:
    """Return ``readme_text`` with all dynamic benchmark parts refreshed."""
    parts: Mapping[str, str] = {
        "benchmark_caption": render_benchmark_caption(comparison),
        "benchmark_table": render_benchmark_table(comparison),
        "benchmark_speed": render_benchmark_speed(comparison),
        "benchmark_accuracy": render_benchmark_accuracy(comparison),
    }
    updated = readme_text
    for part, content in parts.items():
        updated = replace_part(updated, part, content, readme_path)
    return updated


def main(argv: Sequence[str] | None = None) -> None:
    """CLI entry point for regenerating benchmark SVGs and dynamic README sections."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        default=DEFAULT_SOURCE,
        help="Path or URL to subsumes-benchmark's comparison.json",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help="Directory to write benchmark-light.svg and benchmark-dark.svg into",
    )
    parser.add_argument(
        "--readme",
        type=Path,
        default=DEFAULT_README,
        help="Path to README.md whose benchmark markers should be updated",
    )
    parser.add_argument(
        "--no-readme",
        action="store_true",
        help="Only write the SVG files and leave README.md untouched",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit with a non-zero status if generated files differ from disk",
    )
    args = parser.parse_args(argv)

    comparison = Comparison.load(args.source)
    stale: list[Path] = []

    if not args.check:
        args.out.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        target = args.out / theme.filename
        rendered = render_svg(comparison, theme)
        existing = target.read_text(encoding="utf-8") if target.exists() else None
        if existing != rendered:
            stale.append(target)
            if not args.check:
                target.write_text(rendered, encoding="utf-8")
                print(
                    f"wrote {target} ({comparison.corpus}, "
                    f"{comparison.labelled_tasks:,} labelled tasks)"
                )

    if not args.no_readme:
        readme_path: Path = args.readme
        existing_readme = readme_path.read_text(encoding="utf-8")
        updated_readme = render_readme(existing_readme, comparison, readme_path)
        if updated_readme != existing_readme:
            stale.append(readme_path)
            if not args.check:
                readme_path.write_text(updated_readme, encoding="utf-8")
                print(f"updated {readme_path} ({comparison.corpus})")

    if args.check and stale:
        files = ", ".join(str(path) for path in stale)
        sys.exit(f"out of date with {args.source}: {files}; run `make benchmark-charts` to update")


if __name__ == "__main__":
    main()
