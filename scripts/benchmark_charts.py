#!/usr/bin/env python3
"""Generate README benchmark SVGs from subsumes-benchmark's comparison.json.

Reads a ``comparison.json`` file (from a local path or URL) and writes light and dark
transparent-background SVGs showing speed (time to solve a chosen share of the labelled
corpus) and accuracy/soundness across the native checkers.
"""

from __future__ import annotations

import argparse
import json
import math
import urllib.request
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Self, assert_never

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

DEFAULT_SOURCE = (
    "https://raw.githubusercontent.com/georg-wolflein/subsumes-benchmark/"
    "main/comparison/comparison.json"
)
DEFAULT_OUT = Path("assets")
DEFAULT_PERCENTILE = 75
HERO_NAME = "subsumes"
THOUSANDTHS = 1000

# Short display labels so the left label column stays narrow and balanced.
SHORT_LABELS: Mapping[str, str] = {
    "confluent": "Confluent",
}

# Language-binding duplicates omitted from the main README comparison.
EXCLUDED_RUNS: frozenset[str] = frozenset({"subsumes-python", "jsoncompat-python"})

type Appearance = Literal["light", "dark"]
type Unit = Literal["us", "ms", "s"]

FONT_FAMILY = "ui-monospace, 'SFMono-Regular', Menlo, Monaco, Consolas, monospace"


@dataclass(frozen=True)
class Theme:
    """Colors for one README appearance."""

    appearance: Appearance
    filename: str
    accent: str
    ink: str
    sub: str
    muted: str
    grid: str
    grid_strong: str
    bar_other: str
    bar_track: str
    wrong_bar: str
    wrong_text: str


LIGHT = Theme(
    appearance="light",
    filename="benchmark-light.svg",
    accent="#0f8a5f",
    ink="#1f2328",
    sub="#59636e",
    muted="#818b98",
    grid="rgba(31, 35, 40, 0.09)",
    grid_strong="rgba(31, 35, 40, 0.22)",
    bar_other="#b8c0cc",
    bar_track="rgba(31, 35, 40, 0.055)",
    wrong_bar="#e03e3e",
    wrong_text="#cf222e",
)

DARK = Theme(
    appearance="dark",
    filename="benchmark-dark.svg",
    accent="#22c58b",
    ink="#e6edf3",
    sub="#8b949e",
    muted="#6e7681",
    grid="rgba(240, 246, 252, 0.10)",
    grid_strong="rgba(240, 246, 252, 0.22)",
    bar_other="#484f58",
    bar_track="rgba(240, 246, 252, 0.06)",
    wrong_bar="#da3633",
    wrong_text="#f85149",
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
        return self.wrong_no + self.wrong_yes

    @classmethod
    def from_json(cls, raw: Mapping[str, object]) -> Self:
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
    version: str
    outcomes: Outcomes
    seconds_to_solve: Sequence[float]

    @property
    def is_hero(self) -> bool:
        return self.name == HERO_NAME

    def time_at_percent(self, percent: int) -> float | None:
        """Return the seconds needed to solve ``percent``% of labelled tasks, or None."""
        index = percent * (THOUSANDTHS // 100) - 1
        if 0 <= index < len(self.seconds_to_solve):
            return self.seconds_to_solve[index]
        return None

    @classmethod
    def from_json(cls, raw: Mapping[str, object]) -> Self:
        name = _as_str(raw["name"])
        checker = _as_mapping(raw["checker"])
        label = SHORT_LABELS.get(name, _as_str(checker["label"]))
        raw_times = raw["seconds_to_solve"]
        if not isinstance(raw_times, list):
            raise TypeError("seconds_to_solve must be a list")
        times = tuple(_as_float(item) for item in raw_times)
        return cls(
            name=name,
            label=label,
            version=_as_str(checker["version"]),
            outcomes=Outcomes.from_json(_as_mapping(raw["outcomes"])),
            seconds_to_solve=times,
        )


@dataclass(frozen=True)
class Comparison:
    """Parsed subset of ``comparison.json`` needed for the README chart."""

    corpus: str
    labelled_tasks: int
    runs: Sequence[CheckerRun]

    @classmethod
    def from_json(cls, raw: Mapping[str, object]) -> Self:
        raw_runs = raw["runs"]
        if not isinstance(raw_runs, list):
            raise TypeError("runs must be a list")
        runs = tuple(
            CheckerRun.from_json(_as_mapping(item))
            for item in raw_runs
            if _as_str(_as_mapping(item)["name"]) not in EXCLUDED_RUNS
        )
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


def _choose_unit(max_seconds: float) -> Unit:
    if max_seconds < 1e-3:
        return "us"
    if max_seconds < 1.0:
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


def _nice_tick_step(max_val: float, target_ticks: int = 5) -> float:
    """Choose a 1/2/5 * 10^k tick step near ``max_val / target_ticks``."""
    raw = max_val / max(target_ticks, 1)
    exponent = math.floor(math.log10(raw))
    magnitude = 10.0**exponent
    fraction = raw / magnitude
    if fraction <= 1.2:
        step = 1.0
    elif fraction <= 2.5:
        step = 2.0
    elif fraction <= 5.5:
        step = 5.0
    else:
        step = 10.0
    return step * magnitude


def _format_tick(value: float, unit: Unit) -> str:
    if value == 0:
        return "0"
    formatted = f"{int(value)}" if value == int(value) else f"{value:g}"
    return f"{formatted}{_unit_suffix(unit)}"


def _format_duration(seconds: float, axis_unit: Unit) -> str:
    scaled = _scale_to_unit(seconds, axis_unit)
    suffix = _unit_suffix(axis_unit)
    if scaled >= 100:
        return f"{scaled:.0f} {suffix}"
    if scaled >= 10:
        return f"{scaled:.1f} {suffix}"
    if scaled >= 0.1:
        return f"{scaled:.2f} {suffix}"
    # Fall back to the next smaller unit if tiny in the axis unit.
    if axis_unit == "s":
        return _format_duration(seconds, "ms")
    if axis_unit == "ms":
        return _format_duration(seconds, "us")
    return f"{scaled:.2f} {suffix}"


def _format_multiplier(ratio: float) -> str:
    if ratio >= 10:
        return f"{round(ratio)}×"
    return f"{ratio:.1f}×"


def _format_percent(count: int, total: int) -> str:
    pct = 100.0 * count / total if total else 0.0
    if count == 0:
        return "0%"
    return f"{pct:.1f}%"


def _build_description(comparison: Comparison, percentile: int) -> str:
    speed_parts: list[str] = []
    for run in _speed_order(comparison.runs, percentile):
        t = run.time_at_percent(percentile)
        if t is None:
            pct = _format_percent(run.outcomes.correct, comparison.labelled_tasks)
            speed_parts.append(f"{run.label}: did not reach {percentile}% ({pct} solved)")
        else:
            speed_parts.append(f"{run.label}: {_format_duration(t, _choose_unit(t))}")
    acc_parts = [
        f"{run.label}: {_format_percent(run.outcomes.correct, comparison.labelled_tasks)} correct, "
        f"{_format_percent(run.outcomes.wrong, comparison.labelled_tasks)} wrong"
        for run in _accuracy_order(comparison.runs)
    ]
    return (
        f"Benchmark on subsumes-benchmark {comparison.corpus} "
        f"({comparison.labelled_tasks:,} labelled tasks). "
        f"Fastest {percentile}%: {'; '.join(speed_parts)}. "
        f"Accuracy: {'; '.join(acc_parts)}."
    )


def _speed_order(runs: Sequence[CheckerRun], percentile: int) -> Sequence[CheckerRun]:
    def key(run: CheckerRun) -> tuple[int, float, float]:
        t = run.time_at_percent(percentile)
        if t is not None:
            return (0, t, 0.0)
        return (1, -run.outcomes.correct, 0.0)

    return tuple(sorted(runs, key=key))


def _accuracy_order(runs: Sequence[CheckerRun]) -> Sequence[CheckerRun]:
    return tuple(
        sorted(runs, key=lambda r: (-r.outcomes.correct, r.outcomes.wrong, r.label.casefold()))
    )


def render_svg(comparison: Comparison, theme: Theme, percentile: int) -> str:
    """Render the stacked speed + accuracy SVG for ``theme``."""
    width = 660
    label_x = 108
    row_step = 18
    bar_h = 11
    n_rows = len(comparison.runs)
    panel_h = n_rows * row_step - 2

    speed_runs = _speed_order(comparison.runs, percentile)
    acc_runs = _accuracy_order(comparison.runs)

    # Speed geometry.
    times = [t for run in speed_runs if (t := run.time_at_percent(percentile)) is not None]
    if not times:
        raise ValueError(f"no checker reached {percentile}% of the corpus")
    max_time = max(times)
    axis_unit = _choose_unit(max_time)
    max_scaled = _scale_to_unit(max_time, axis_unit)
    tick_step = _nice_tick_step(max_scaled, target_ticks=5)

    speed_bar_max = 398.0
    px_per_unit = speed_bar_max / max_scaled
    ticks: list[float] = [0.0]
    while ticks[-1] + tick_step <= max_scaled * 1.001:
        ticks.append(ticks[-1] + tick_step)

    hero_time = next(
        (t for run in speed_runs if run.is_hero and (t := run.time_at_percent(percentile))),
        min(times),
    )

    # Vertical layout.
    speed_title_y = 12
    speed_top = 22
    speed_axis_y = panel_h + 13
    divider_y = speed_top + panel_h + 27
    acc_title_y = divider_y + 17
    acc_top = acc_title_y + 10
    acc_legend_y = panel_h + 13
    total_height = acc_top + panel_h + 20

    acc_bar_w = 380.0
    total_tasks = comparison.labelled_tasks

    title = f"subsumes benchmark ({comparison.corpus})"
    desc = _build_description(comparison, percentile)

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {total_height}" '
        f'role="img" aria-labelledby="title desc">',
        f'  <title id="title">{escape(title)}</title>',
        f'  <desc id="desc">{escape(desc)}</desc>',
        f'  <g font-family="{FONT_FAMILY}">',
        # ---- Speed panel ----
        f'    <text x="{label_x}" y="{speed_title_y}" font-size="10.5" font-weight="600" '
        f'fill="{theme.sub}">Speed — time to solve fastest {percentile}% of corpus '
        f"(lower is better)</text>",
        f'    <g transform="translate({label_x}, {speed_top})">',
        f'      <g stroke="{theme.grid}" stroke-width="1" aria-hidden="true">',
    ]

    for tick in ticks:
        x = tick * px_per_unit
        lines.append(f'        <line x1="{x:.1f}" y1="0" x2="{x:.1f}" y2="{panel_h}"/>')
    lines.append("      </g>")

    lines.append(
        f'      <g font-size="9.5" fill="{theme.muted}" text-anchor="middle" aria-hidden="true">'
    )
    for tick in ticks:
        x = tick * px_per_unit
        lines.append(
            f'        <text x="{x:.1f}" y="{speed_axis_y}">'
            f"{escape(_format_tick(tick, axis_unit))}</text>"
        )
    lines.append("      </g>")

    lines.append('      <g font-size="11" text-anchor="end">')
    for idx, run in enumerate(speed_runs):
        y = idx * row_step + 12
        reached = run.time_at_percent(percentile) is not None
        if run.is_hero:
            lines.append(
                f'        <text x="-10" y="{y}" font-weight="700" '
                f'fill="{theme.ink}">{escape(run.label)}</text>'
            )
        else:
            fill = theme.sub if reached else theme.muted
            lines.append(f'        <text x="-10" y="{y}" fill="{fill}">{escape(run.label)}</text>')
    lines.append("      </g>")

    for idx, run in enumerate(speed_runs):
        bar_y = idx * row_step + 2
        text_y = idx * row_step + 11.5
        t = run.time_at_percent(percentile)
        if t is not None:
            bar_w = max(3.5, _scale_to_unit(t, axis_unit) * px_per_unit)
            fill = theme.accent if run.is_hero else theme.bar_other
            dur = _format_duration(t, axis_unit)
            lines.append(
                f'      <rect x="0" y="{bar_y}" width="{bar_w:.1f}" height="{bar_h}" '
                f'fill="{fill}" aria-label="{escape(run.label)}: {escape(dur)}"/>'
            )
            label_x_pos = bar_w + 8.0
            if run.is_hero:
                lines.append(
                    f'      <text x="{label_x_pos:.1f}" y="{text_y:.1f}" font-size="10.5" '
                    f'font-weight="700" fill="{theme.ink}">{escape(dur)}</text>'
                )
            else:
                mult = _format_multiplier(t / hero_time)
                lines.append(
                    f'      <text x="{label_x_pos:.1f}" y="{text_y:.1f}" font-size="10.5" '
                    f'fill="{theme.sub}">{escape(dur)} '
                    f'<tspan fill="{theme.muted}">({escape(mult)})</tspan></text>'
                )
        else:
            solved_pct = _format_percent(run.outcomes.correct, total_tasks)
            wrong_pct = _format_percent(run.outcomes.wrong, total_tasks)
            note = (
                f"did not reach {percentile}% ({solved_pct} solved, {wrong_pct} wrong)"
                if run.outcomes.wrong > 0
                else f"did not reach {percentile}% ({solved_pct} solved)"
            )
            lines.append(
                f'      <rect x="0" y="{bar_y}" width="{speed_bar_max:.1f}" height="{bar_h}" '
                f'fill="none" stroke="{theme.grid_strong}" stroke-dasharray="3 3"/>'
            )
            lines.append(
                f'      <text x="8" y="{bar_y + 9}" font-size="9.5" '
                f'fill="{theme.muted}">{escape(note)}</text>'
            )

    lines.extend(
        [
            "    </g>",
            f'    <line x1="0" y1="{divider_y}" x2="{width}" y2="{divider_y}" '
            f'stroke="{theme.grid}" stroke-width="1"/>',
            # ---- Accuracy panel ----
            f'    <text x="{label_x}" y="{acc_title_y}" font-size="10.5" font-weight="600" '
            f'fill="{theme.sub}">Accuracy — {total_tasks:,} labelled tasks '
            f"(correct vs wrong verdicts)</text>",
            f'    <g transform="translate({label_x}, {acc_top})">',
            f'      <g fill="{theme.bar_track}" aria-hidden="true">',
        ]
    )

    for idx in range(n_rows):
        lines.append(
            f'        <rect x="0" y="{idx * row_step + 2}" '
            f'width="{acc_bar_w:.0f}" height="{bar_h}"/>'
        )
    lines.append("      </g>")

    lines.append('      <g font-size="11" text-anchor="end">')
    for idx, run in enumerate(acc_runs):
        y = idx * row_step + 12
        if run.is_hero:
            lines.append(
                f'        <text x="-10" y="{y}" font-weight="700" '
                f'fill="{theme.ink}">{escape(run.label)}</text>'
            )
        else:
            lines.append(
                f'        <text x="-10" y="{y}" fill="{theme.sub}">{escape(run.label)}</text>'
            )
    lines.append("      </g>")

    for idx, run in enumerate(acc_runs):
        bar_y = idx * row_step + 2
        text_y = idx * row_step + 11.5
        corr_w = acc_bar_w * run.outcomes.correct / total_tasks if total_tasks else 0.0
        wrong_w = acc_bar_w * run.outcomes.wrong / total_tasks if total_tasks else 0.0
        fill = theme.accent if run.is_hero else theme.bar_other
        corr_pct = _format_percent(run.outcomes.correct, total_tasks)
        wrong_pct = _format_percent(run.outcomes.wrong, total_tasks)

        lines.append(
            f'      <rect x="0" y="{bar_y}" width="{corr_w:.1f}" height="{bar_h}" '
            f'fill="{fill}" aria-label="{escape(run.label)}: {corr_pct} correct"/>'
        )
        if wrong_w > 0:
            wrong_x = acc_bar_w - wrong_w
            lines.append(
                f'      <rect x="{wrong_x:.1f}" y="{bar_y}" width="{wrong_w:.1f}" '
                f'height="{bar_h}" fill="{theme.wrong_bar}" '
                f'aria-label="{escape(run.label)}: {wrong_pct} wrong"/>'
            )

        if run.is_hero:
            wrong_color = theme.accent if run.outcomes.wrong == 0 else theme.wrong_text
            lines.append(
                f'      <text x="{acc_bar_w + 8:.0f}" y="{text_y:.1f}" font-size="10" '
                f'font-weight="700" fill="{theme.ink}">{corr_pct} '
                f'<tspan fill="{wrong_color}">· {wrong_pct} wrong</tspan></text>'
            )
        else:
            wrong_color = theme.muted if run.outcomes.wrong == 0 else theme.wrong_text
            lines.append(
                f'      <text x="{acc_bar_w + 8:.0f}" y="{text_y:.1f}" font-size="10" '
                f'fill="{theme.sub}">{corr_pct} '
                f'<tspan fill="{wrong_color}">· {wrong_pct} wrong</tspan></text>'
            )

    # Compact legend under the accuracy bars so the Unknown track is self-explanatory.
    lines.extend(
        [
            f'      <g transform="translate(0, {acc_legend_y})" font-size="9.5" '
            f'fill="{theme.muted}" aria-hidden="true">',
            f'        <rect x="0" y="-7.5" width="8" height="8" fill="{theme.accent}"/>',
            '        <text x="12" y="0">Correct (subsumes)</text>',
            f'        <rect x="134" y="-7.5" width="8" height="8" fill="{theme.bar_other}"/>',
            '        <text x="146" y="0">Correct (other)</text>',
            f'        <rect x="252" y="-7.5" width="8" height="8" fill="{theme.bar_track}" '
            f'stroke="{theme.grid_strong}"/>',
            '        <text x="264" y="0">Unknown</text>',
            f'        <rect x="324" y="-7.5" width="8" height="8" fill="{theme.wrong_bar}"/>',
            '        <text x="336" y="0">Wrong</text>',
            "      </g>",
            "    </g>",
            "  </g>",
            "</svg>",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> None:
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
        "--percentile",
        type=int,
        default=DEFAULT_PERCENTILE,
        help="Corpus share (1-99) for the speed chart (default: 75)",
    )
    args = parser.parse_args(argv)
    if not 1 <= args.percentile <= 99:
        parser.error("--percentile must be between 1 and 99")

    comparison = Comparison.load(args.source)
    args.out.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        target = args.out / theme.filename
        target.write_text(render_svg(comparison, theme, args.percentile), encoding="utf-8")
        print(f"wrote {target} ({comparison.corpus}, {comparison.labelled_tasks:,} labelled tasks)")


if __name__ == "__main__":
    main()
