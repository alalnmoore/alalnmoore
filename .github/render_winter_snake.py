"""Dress a Platane/snk contribution SVG without changing its cells, route or clock."""

import argparse
from bisect import bisect_left
import random
import re
from datetime import datetime, timedelta, timezone
from math import atan2, degrees
from pathlib import Path
from string import Template
from xml.etree import ElementTree as ET


SCENE = Path(__file__).with_name("winter-scene.svg")
GRID_X, GRID_Y, GRID_WIDTH = 72, 270, 1090
PITCH = 16


def local_svg(element):
    """Serialize a single upstream element in the enclosing SVG namespace."""
    element.tag = element.tag.rsplit("}", 1)[-1]
    return ET.tostring(element, encoding="unicode")


def motion_track(css, part):
    # snk groups equal positions (e.g. "0%,99%") and omits collinear steps.
    rule = re.search(r"@keyframes\s+" + re.escape(part) + r"\s*\{((?:[^{}]*\{[^{}]*\})+)\}", css)
    if not rule:
        raise ValueError(f"No movement keyframes for snake segment {part}")
    positions = {}
    for selectors, x, y in re.findall(
        r"([\d.,%\s]+)\{transform:translate\(([-.\d]+)px,\s*([-.\d]+)px\)\}", rule[1]
    ):
        for selector in selectors.split(","):
            positions[float(selector.strip().rstrip("%"))] = (float(x), float(y))
    if 0 not in positions:
        raise ValueError(f"Missing starting position for snake segment {part}")
    positions[100] = positions[0]
    return sorted(positions.items())


def face_animation(steps, duration):
    looks, tilts, directions = [], [], []
    for (begin, (x, y)), (end, (nx, ny)) in zip(steps, steps[1:]):
        if (x, y) == (nx, ny):
            continue
        dx = (nx > x) - (nx < x)
        dy = (ny > y) - (ny < y)
        # Hold a direction along straight runs, then ease through the corner.
        stop = max(begin, end - min(.28, (end - begin) / 2))
        keys = f"{begin:g}%,{stop:g}%"
        looks.append(f"{keys}{{transform:translate({1.4*dx:g}px,{dy:g}px)}}")
        tilts.append(f"{keys}{{transform:rotate({-12*dx+3*dy}deg)}}")
        angle = degrees(atan2(dy, dx))
        directions.append(f"{begin:g}%{{transform:rotate({angle:g}deg)}}")
    return (
        "@keyframes gaze{" + "".join(looks) + "}\n"
        "@keyframes capTilt{" + "".join(tilts) + "}\n"
        "@keyframes facing{" + "".join(directions) + "}\n"
        f".gaze{{animation:gaze {duration} linear infinite}}\n"
        f".cap-tilt{{animation:capTilt {duration} linear infinite;transform-origin:8px 2px}}\n"
        f".facing{{animation:facing {duration} steps(1,end) infinite}}"
    )


def spine_animation(tracks, duration):
    # Interpolate each segment at the union of all its neighbours' turns. This
    # keeps the tapered beads joined even where the solver takes a tight corner.
    times = sorted({t for track in tracks for t, _ in track})

    def centre(track, t):
        i = bisect_left(track, t, key=lambda step: step[0])
        end, (bx, by) = track[i]
        if end == t:
            return (bx + 8, by + 8)
        start, (ax, ay) = track[i - 1]
        fraction = (t - start) / (end - start)
        return (ax + (bx - ax) * fraction + 8, ay + (by - ay) * fraction + 8)

    def pair(point):
        return " ".join(f"{coordinate:.1f}".removesuffix(".0") for coordinate in point)

    def curve(t):
        tail, *rest = [centre(track, t) for track in reversed(tracks)]
        path = ["M" + pair(tail)]
        for bend, towards in zip(rest, rest[1:]):
            middle = tuple((a + b) / 2 for a, b in zip(bend, towards))
            path.append("Q" + pair(bend) + " " + pair(middle))
        if rest:
            path.append("L" + pair(rest[-1]))
        return "".join(path)

    values = [curve(t) for t in times]
    return (
        f'<path class="still-spine" d="{values[0]}"/>'
        f'<path class="moving-spine" d="{values[0]}"><animate attributeName="d" '
        f'dur="{duration}" repeatCount="indefinite" '
        f'keyTimes="{";".join(f"{t/100:g}" for t in times)}" values="{";".join(values)}"/></path>'
    )


def snowfall(count, depth, seed):
    rng = random.Random(seed)
    flakes = []
    for i in range(count):
        x = round((i + rng.uniform(.12, .88)) * 1200 / count)
        drift = rng.randint(8, 24) * (-1 if i % 2 else 1)
        if depth == "far":
            radius = round(rng.uniform(1.05, 2.15), 2)
            glyph = f'<circle r="{radius}" fill="#def7f4"/>'
            duration = rng.uniform(9.5, 14)
        else:
            size = round(rng.uniform(.91, 1.37), 2)
            if i % 3:
                glyph = f'<g class="turn"><use href="#crystal" transform="scale({size})"/></g>'
            else:
                glyph = '<circle r="2.9" fill="#fffcf2" stroke="#90c2c7" stroke-width=".7"/>'
            duration = rng.uniform(5.5, 8.6)
        delay = rng.uniform(-duration, 0)
        style = (f"--drift:{drift}px;--return:{-drift}px;--fall:{duration:.2f}s;"
                 f"--phase:{delay:.2f}s;--spin:{8+i%6}s")
        flakes.append(f'<g transform="translate({x} 0)"><g class="fall" style="{style}">{glyph}</g></g>')
    return "\n".join(flakes)


def calendar_art(source, as_of):
    css = source.find("{*}style").text
    cells, tail = [], []
    tracks = []
    duration = re.search(r"\.s\s*\{[^}]*animation:[^;}]*?([\d.]+ms)", css)
    if not duration:
        raise ValueError("Missing snk animation duration")
    head = None
    caps = []
    coords = []
    active_days = 0
    for element in source.findall("{*}rect"):
        classes = element.get("class", "").split()
        if classes[:1] == ["c"]:
            col, row = int(float(element.get("x")) // PITCH), int(float(element.get("y")) // PITCH)
            coords.append((col, row))
            active_days += len(classes) > 1
            if len(classes) == 1 and (col * 17 + row * 7) % 23 == 0:
                x, y = element.get("x"), element.get("y")
                landing = ""
                if len(caps) % 4 == 1:
                    delay = (row + col) % 7
                    landing = (f'<g transform="translate(6 0)"><g class="landing" style="animation-delay:{delay}s">'
                               '<use href="#crystal" transform="scale(.55)"/></g></g>')
                caps.append(f'<g transform="translate({x} {y})">{landing}<use class="cell-cap" href="#frostLip"/></g>')
            cells.append(local_svg(element))
        elif classes[:1] == ["s"]:
            tracks.append(motion_track(css, classes[1]))
            if "s0" in classes:
                head = '<g class="s s0" id="snake-head"><use href="#serpent"/></g>'
            else:
                element.set("rx", str(float(element.get("width")) / 2))
                element.set("ry", str(float(element.get("height")) / 2))
                tail.append(local_svg(element))
    if not coords or head is None:
        raise ValueError("Expected both the contribution calendar and an animated snake")
    last_col, last_row = max(coords)
    scale = GRID_WIDTH / ((last_col + 1) * PITCH)

    # The fresh graph and the UTC run can straddle midnight. Match the actual
    # last weekday in the graph to the nearest date, including Sunday's rollover.
    sunday_weekday = (as_of.weekday() + 1) % 7
    end = as_of + timedelta(days=(last_row - sunday_weekday + 3) % 7 - 3)
    first_sunday = end - timedelta(days=last_col * 7 + last_row)
    months = []
    for col in range(last_col + 1):
        sunday = first_sunday + timedelta(weeks=col)
        first_partial_month = col == 0 and (sunday + timedelta(weeks=2)).month == sunday.month
        if (sunday.day <= 7 or first_partial_month) and col < last_col:
            months.append(f'<text x="{GRID_X + (col*PITCH+2)*scale:.1f}" y="242">{sunday.month}月</text>')
    weekdays = []
    for row, name in [(1, "一"), (3, "三"), (5, "五")]:
        y = GRID_Y + (row * PITCH + 8) * scale
        weekdays.append(f'<text x="54" y="{y:.1f}" dominant-baseline="middle" text-anchor="end">周{name}</text>')
    return dict(
        source_style=css, face_style=face_animation(tracks[0], duration[1]),
        days="\n".join(cells), spine=spine_animation(tracks, duration[1]),
        body="\n".join(reversed(tail)) + "\n" + head,
        caps="\n".join(caps), calendar_transform=f"translate({GRID_X} {GRID_Y}) scale({scale:.6f})",
        labels="\n".join(months + weekdays), active_days=active_days,
    )


def build(source_file, output_file):
    calendar = calendar_art(ET.parse(source_file).getroot(), datetime.now(timezone.utc).date())
    graphic = Template(SCENE.read_text(encoding="utf-8")).substitute(
        **calendar, powder=snowfall(67, "far", 83), crystals=snowfall(29, "near", 57)
    )
    ET.fromstring(graphic)
    output_file.write_text(graphic, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.source, args.output)
