"""Resolve editorial notes against book.yml, then render the same data in HTML and SVG."""

import json
import re
import shutil
import subprocess
import textwrap
from collections import Counter
from html import escape as esc
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

TEMPLATE = Path(__file__).parent / "templates/story_map.html"
COLORS = ("#286293", "#8b536d", "#b34423", "#15766c", "#267686", "#ae5725", "#546748")
INK, MUTED, RED, PAPER = "#192f43", "#536679", "#ab3e20", "#fbfaf5"


def resolve(root, book):
    """Keep stable file keys in YAML, positional IDs only in the exported reader."""
    source = root / "editorial/story-map.yml"
    notes = (yaml.safe_load(source.read_text()) or {}) if source.exists() else {}
    sections = notes.get("sections", {})
    chapters, index = [], {}
    practice = []

    def add(name, group, number, label):
        key = Path(name).relative_to("manuscript").with_suffix("").as_posix()
        index[key] = len(chapters)
        info = sections.get(key, {})
        if not isinstance(info, dict) or not isinstance(info.get("people", []), list) or not all(
            isinstance(person, str) for person in info.get("people", [])
        ):
            raise ValueError(f"{key} — в people нужен список персонажей")
        title = (root / name).read_text().splitlines()[0].removeprefix("# ")
        chapters.append(
            {
                "number": number,
                "title": title,
                "group": group,
                "label": label,
                "kind": key.split("/")[0],
                "people": info.get("people", []),
                "summary": info.get("summary", ""),
                "short": info.get("short", ""),
            }
        )
        return info

    front = book.get("front", [])
    for i, path in enumerate(front, 1):
        add(path, "Вступление", "П" if len(front) == 1 else f"В{i}", "Вступление")
    num = 0
    for part in book["parts"]:
        for path in part["chapters"]:
            num += 1
            add(path, part["title"], str(num), f"Глава {num}")
    end = len(chapters)

    def locate(key, chapter_only=False):
        pos = index.get(key, -1)
        if not (len(front) if chapter_only else 0) <= pos < end:
            raise ValueError(f"{source} — проверьте ссылку на раздел {key}")
        return pos

    for j, path in enumerate(book.get("appendices", []), 1):
        info = add(path, "Приложения", f"П{j}", f"Приложение {j}")
        refs = [locate(key, True) for key in info.get("practice", [])]
        if len(set(refs)) != len(refs):
            raise ValueError(f"{path} — повтор главы в practice")
        practice.append(sorted(refs))
    unknown = sections.keys() - index.keys()
    if unknown:
        raise ValueError(f"{source} — лишние разделы {unknown}")
    routes, extra = [], []
    for i, route in enumerate(notes.get("routes", [])):
        if not isinstance(route.get("stops"), dict):
            raise TypeError(f"{source} — задайте stops как соответствие разделов и подписей")
        color = route.get("color", COLORS[i % len(COLORS)])
        if not isinstance(color, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", color):
            raise ValueError(f"Цвет линии {route['name']} должен иметь вид #123456")
        stops = sorted((locate(k), str(cap or "")) for k, cap in route["stops"].items())
        if not stops or not route["name"] or any(r[0] == route["name"] for r in routes):
            raise ValueError(f"Пустая или повторная линия {route['name']}")
        routes.append((route["name"], route.get("cast", ""), color, route.get("summary", ""), stops))
    for edge in notes.get("extra", []):
        a, b = locate(edge["from"]), locate(edge["to"])
        if a >= b or any(x[:3] == (a, b, edge["title"]) for x in extra):
            raise ValueError(f"Проверьте направление или повтор связи «{edge['title']}»")
        extra.append((a, b, edge["title"], edge.get("note", "")))
    return {"chapters": chapters, "routes": routes, "extra": extra, "practice": practice}, notes


def text(x, y, value, size=18, color=INK, bold=False, anchor="middle", font="Arial, sans-serif"):
    weight = 700 if bold else 400
    return (
        f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="{font}" '
        f'font-size="{size}" font-weight="{weight}" fill="{color}">{esc(str(value))}</text>'
    )


def circle(x, y, r, color, stroke="none", width=0):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}" stroke="{stroke}" stroke-width="{width}"/>'


def line(path, color, width=2):
    return f'<path d="{esc(path)}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round" stroke-linecap="round"/>'


def hit(key, i, title, x, y, w, h):
    return (
        f'<g class="hit {key}" data-{key}="{i}" role="button" aria-label="{esc(title)}" tabindex="0">'
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="transparent"/>'
    )


def wrap(value, width, limit=2):
    rows = [s for chunk in value.split("|") for s in textwrap.wrap(chunk, width)]
    if len(rows) > limit:
        rows[limit - 1] = rows[limit - 1][: width - 1].rstrip() + "…"
    return rows[:limit]


def draw(book, data, notes):
    chapters, routes = data["chapters"], data["routes"]
    count = len(chapters) - len(data["practice"])
    freq = Counter(n for *_, stops in routes for n, _ in stops)
    # Unassigned chapters remain visible while the author is planning the story.
    missing = [(n, "") for n in range(count) if not freq[n]]
    rows = []
    tracks = [(i, route[-1]) for i, route in enumerate(routes)]
    for i, stops in [*tracks, (None, missing)]:
        if not stops:
            continue
        lanes = (len(stops) + 7) // 8
        length, remainder = divmod(len(stops), lanes)
        start = 0
        for lane in range(lanes):
            end = start + length + (lane < remainder)
            rows.append((i, stops[start:end], lane > 0))
            start = end
    finale = notes.get("finale")
    joined = [r for r, (_, stops, _) in enumerate(rows) if len(stops) > 1 and stops[-1][0] == count - 1]
    # A shared finale needs consecutive lanes. Otherwise show it on each lane.
    if (
        not finale
        or len(joined) < 2
        or joined[-1] - joined[0] + 1 != len(joined)
        or len(finale.get("lines", [])) * 23 + 100 > (len(joined) - 1) * 64 + 70
    ):
        joined = []
    highlights = [(j, e["highlight"]) for j, e in enumerate(notes.get("extra", [])) if e.get("highlight")]
    bottom = 158 + 128 * len(rows)
    h = bottom + (76 + 114 * ((len(highlights) + 3) // 4) if highlights else 22)
    title = book["title"]
    author = book.get("author") or ""
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1660" height="{h}" viewBox="0 0 1660 {h}" role="group" aria-labelledby="map-title">',
        f'<title id="map-title">{esc(title)}. Связи между главами</title>',
        '<defs><pattern id="grid" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="0.9" fill="#d9e0db"/></pattern></defs>',
        f'<rect width="100%" height="100%" fill="{PAPER}"/>',
        f'<rect y="140" width="100%" height="{bottom - 140}" fill="url(#grid)"/>',
        text(
            44,
            43,
            "КАРТА СЮЖЕТА" + ("    /    " + author.upper() if author else ""),
            16,
            RED,
            True,
            "start",
        ),
        line("M44 140H1616", "#c5cfcf"),
    ]
    for j, part in enumerate(wrap(title, 43)):
        svg.append(
            text(
                42,
                105 if len(title) <= 29 else 84 + j * 36,
                part,
                49 if len(title) <= 29 else 31,
                INK,
                True,
                "start",
                "Georgia, serif",
            )
        )
    svg.extend(
        [
            circle(1110, 85, 16, INK),
            text(1110, 91, 1, 16, "white", True),
            text(1140, 91, "Глава", 18, MUTED, False, "start"),
            circle(1280, 85, 22, PAPER, INK, 2),
            circle(1280, 85, 16, INK),
            text(1280, 91, 1, 16, "white", True),
            text(1310, 91, "На нескольких линиях", 18, MUTED, False, "start"),
        ]
    )

    def level(r):
        return 202 + 128 * r

    if joined:
        center = (level(joined[0]) + level(joined[-1])) // 2
    for r, (ri, stops, continued) in enumerate(rows):
        y = level(r)
        if ri is None:
            name, people, color = ("Без линии" if routes else "Порядок чтения"), "", MUTED
            svg.append("<g>")
        else:
            name, people, color = routes[ri][:3]
            svg.append(f'<g data-track="{ri}">')
            svg.append(hit("route", ri, name, 30, y - 39, 225, 112))
        icon = notes["routes"][ri].get("icon") if ri is not None else None
        if icon:
            svg.append(f'<g transform="translate(43 {y - 16})">{line(icon, color, 2.4)}</g>')
        for k, label in enumerate(wrap(name, 13 if icon else 17)):
            svg.append(text(88 if icon else 44, y + 6 + k * 22, label, 19, color, True, "start"))
        if people or continued:
            svg.append(
                text(
                    44,
                    y + 54,
                    wrap("Продолжение" if continued else people, 22, 1)[0],
                    16,
                    MUTED,
                    False,
                    "start",
                )
            )
        if ri is not None:
            svg.append("</g>")
        joins = r in joined
        nodes = stops[:-1] if joins else stops
        last = 1220 if joins else 1515
        xs = [round(340 + (last - 340) * k / max(1, len(nodes) - 1)) for k in range(len(nodes))]
        d = f"M265 {y}H{xs[-1]}"
        if joins:
            dest = center + round(52 * (joined.index(r) / (len(joined) - 1) - 0.5))
            d += f" H1330 C1400 {y} 1380 {dest} 1459 {dest} H1510"
        svg.extend([line(d, PAPER, 13), line(d, color, 6), circle(265, y, 5, color)])
        for j, ((i, cap), x) in enumerate(zip(nodes, xs)):
            c = chapters[i]
            if j:
                svg.append(line(f"M{(xs[j - 1] + x) // 2 - 4} {y - 6}l7 6 -7 6", color, 3))
            svg.append(hit("chapter", i, c["title"], x - 83, y - 29, 166, 112))
            if freq[i] > 1:
                svg.append(circle(x, y, 25, PAPER, color, 2.5))
            svg.extend([circle(x, y, 19, color), text(x, y + 6, c["number"], 16, "white", True)])
            for k, label in enumerate(wrap(cap or c["short"] or c["title"], 15 if len(nodes) >= 8 else 17)):
                svg.append(text(x, y + 49 + k * 21, label, 17))
            svg.append("</g>")
        svg.append("</g>")
    if joined:
        c = chapters[count - 1]
        svg.extend(
            [
                hit("chapter", count - 1, c["title"], 1420, center - 89, 220, 218),
                text(1520, center - 68, "ФИНАЛ", 15, RED, True),
                circle(1520, center, 53, PAPER, INK, 3),
                circle(1520, center, 46, INK),
                text(1520, center + 14, c["number"], 40, "white", True),
                text(1520, center + 82, finale["title"], 19, INK, True),
            ]
        )
        for k, caption in enumerate(finale.get("lines", [])):
            svg.append(text(1520, center + 109 + 23 * k, caption, 16, MUTED))
        svg.append("</g>")
    if highlights:
        svg.extend(
            [
                line(f"M44 {bottom}H1616", "#c5cfcf"),
                text(44, bottom + 42, "ДЕТАЛИ, КОТОРЫЕ ВОЗВРАЩАЮТСЯ", 16, RED, True, "start"),
            ]
        )
    for pos, (j, caption) in enumerate(highlights):
        a, b, name, _ = data["extra"][j]
        x, y = 45 + pos % 4 * 400, bottom + 90 + pos // 4 * 114
        svg.extend(
            [
                hit("echo", j, name, x - 8, y - 26, 380, 103),
                line(f"M{x + 16} {y}h69", INK),
                line(f"M{x + 48} {y - 5}l6 5 -6 5", INK),
            ]
        )
        for k, i in enumerate((a, b)):
            svg.extend(
                [
                    circle(x + 17 + 68 * k, y, 17, INK),
                    text(x + 17 + 68 * k, y + 6, chapters[i]["number"], 15, "white", True),
                ]
            )
        svg.append(text(x + 119, y + 6, wrap(name, 24, 1)[0], 17, INK, True, "start"))
        for k, label in enumerate(wrap(caption, 40)):
            svg.append(text(x, y + 42 + k * 20, label, 16, MUTED, False, "start"))
        svg.append("</g>")
    return "".join(svg) + "</svg>"


def generate(root, book):
    data, notes = resolve(root, book)
    svg = draw(book, data, notes)
    payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    html = TEMPLATE.read_text().replace("<!--TITLE-->", esc(book["title"]))
    html = html.replace("/*DATA*/", payload).replace("<!--MAP-->", svg)
    out = root / "editorial"
    out.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        folder = Path(tmp)
        (folder / "story-map.svg").write_text(svg)
        (folder / "story-map.html").write_text(html)
        if shutil.which("rsvg-convert"):
            subprocess.run(
                [
                    "rsvg-convert",
                    "-w",
                    "2656",
                    "-o",
                    str(folder / "story-map.png"),
                    str(folder / "story-map.svg"),
                ],
                check=True,
            )
        elif (out / "story-map.png").exists():
            raise ValueError("Для обновления существующей PNG-карты установите rsvg-convert")
        else:
            print("Без rsvg-convert доступны HTML и SVG.")
        for path in folder.iterdir():
            path.replace(out / path.name)
