"""One directory per book. All paths in book.yml are relative to that directory."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.parse import unquote
from xml.etree import ElementTree

import yaml

BOOKS = Path(__file__).resolve().parent
OUT = BOOKS.parent / "dist"
TEMPLATE = BOOKS / "templates/book.typ"
LINK = re.compile(r'(!?)\[([^\]]*)\]\(([^)]+)\)')
WORDS = re.compile(r"[^\W_]+(?:[-’][^\W_]+)*")


def manifest(root):
    data = yaml.safe_load((root / "book.yml").read_text())
    if not data["title"] or not data["parts"]:
        raise ValueError("Нужны название и хотя бы одна часть")
    return data


def entries(data):
    for path in data.get("front", []):
        yield "front", path
    for part in data["parts"]:
        if not part["chapters"]:
            raise ValueError(f'Нет глав в части {part["title"]}')
        for path in part["chapters"]:
            yield "chapters", path
    for kind in ("appendices", "back"):
        for path in data.get(kind, []):
            yield kind, path


def local(root, path):
    target = path.resolve()
    if not target.is_relative_to(root) or not target.is_file() or not target.stat().st_size:
        raise ValueError(f"Файл отсутствует, пуст или вне книги: {path}")
    return target


def picture(root, path):
    path = local(root, path)
    if path.suffix == ".svg":
        if not ElementTree.parse(path).getroot().tag.endswith("svg"):
            raise ValueError(f"Неверный SVG: {path}")
    elif path.suffix in (".png", ".jpg", ".jpeg"):
        with path.open("rb") as stream:
            if not stream.read(8).startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
                raise ValueError(f"Повреждён рисунок: {path}")
    else:
        raise ValueError(f"Нужен SVG, PNG или JPEG: {path}")
    return path


def check(root, data):
    spec = data.get("checks", {})
    paths = list(entries(data))
    errors, paragraphs, art = [], {}, set()
    for kind in ("chapters", "appendices"):
        names = [Path(p).name for k, p in paths if k == kind]
        if kind in spec and len(names) != spec[kind]:
            errors.append(f"{kind}: нужно {spec[kind]}, найдено {len(names)}")
        for i, name in enumerate(names, 1):
            if not re.fullmatch(fr"{i:02}-[a-z0-9-]+\.md", name):
                errors.append(f"Нарушена нумерация {kind}: {i:02} — {name}")
    if len(data["parts"]) != spec.get("parts", len(data["parts"])):
        errors.append("Неверное число частей")
    expected = {root / p for _, p in paths}
    if len(expected) != len(paths):
        errors.append("Повтор файла в манифесте")
    for path in (root / "manuscript").rglob("*.md"):
        if path not in expected:
            errors.append(f"Файла нет в манифесте: {path}")
    if spec.get("toc"):
        toc = local(root, root / "README.md").read_text()
        wanted = [p for _, p in paths]
        found = [dest for _, _, dest in LINK.findall(toc) if dest.startswith("manuscript/")]
        if found != wanted:
            errors.append("Оглавление README.md расходится с book.yml")
    if data.get("cover_template"):
        local(root, root / data["cover_template"])
    for obj, key in [(data, "cover")] + [(part, "image") for part in data["parts"]]:
        if spec.get("illustrated") or obj.get(key):
            pic = picture(root, root / obj[key])
            if pic in art:
                errors.append(f"Повтор заставки: {pic}")
            art.add(pic)
    for kind, name in paths + [("readme", "README.md")]:
        try:
            path = local(root, root / name)
            source = path.read_text().strip()
            if kind != "readme" and path.parent != root / "manuscript" / kind:
                errors.append(f"{name}: неверный раздел")
            if not re.match(r"^# .+\n\s*\S", source) or len(re.findall("^# ", source, re.M)) != 1:
                errors.append(f"{name}: нужен один H1 и текст")
            elif kind == "chapters" and not WORDS.search(LINK.sub("", source.split("\n", 1)[1])):
                errors.append(f"{name}: нет текста главы")
            if kind == "chapters" and re.match(r"^# (?:Глава +)?\d+[. )]", source):
                errors.append(f"{name}: номер главы ставится автоматически")
            if re.search(r"\b(?:TODO|FIXME|TBD|ЗАГЛУШКА|ДОПИСАТЬ)\b|\{\{[<%]", source):
                errors.append(f"{name}: служебная пометка")
            images = []
            for image, alt, url in LINK.findall(source):
                if url.startswith(("https://", "http://", "mailto:")) and not image:
                    continue
                dest, _, anchor = unquote(url).partition("#")
                base = BOOKS if kind == "readme" and not image else root
                target = local(base, path.parent / dest if dest else path)
                if image:
                    if not alt.strip():
                        errors.append(f"{name}: пустое описание рисунка")
                    images.append(picture(root, target))
                elif kind != "readme" and target not in expected:
                    errors.append(f"{name}: ссылка ведёт за пределы рукописи: {url}")
                elif anchor:
                    headings = re.findall(r"^#+ (.*)$", target.read_text(), re.M)
                    if anchor.lower() not in {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}:
                        errors.append(f"{name}: нет раздела {url}")
            if kind == "chapters" and spec.get("illustrated") and not set(images) - art:
                errors.append(f"{name}: нет отдельной иллюстрации")
            art.update(images)
            for paragraph in source.split("\n\n"):
                normalized = " ".join(paragraph.split())
                if len(normalized) > 90 and normalized in paragraphs:
                    errors.append(f"{name}: повтор из {paragraphs[normalized]}: {normalized[:45]}")
                paragraphs[normalized] = name
        except (ValueError, ElementTree.ParseError) as exc:
            errors.append(f"{name}: {exc}")
    if errors:
        raise ValueError("\n".join(errors))
    print(f"Проверка пройдена. Разделов текста {len(paths)}, рисунков {len(art)}.")


def stats(root, data, include_pages=False):
    count = chars = 0
    for kind, path in entries(data):
        if not (root / path).exists():
            print(path, "— нет файла")
            continue
        source = LINK.sub(lambda m: "" if m[1] else m[2], (root / path).read_text())
        words = len(WORDS.findall(source))
        print(f"{Path(path).stem:35} {words:5} слов")
        if kind != "back":
            count += words
            chars += len(source)
    print(f"С предисловием и приложениями, без концевых материалов: {count} слов, {chars} знаков с разметкой.")
    pdf = OUT / (root.name + ".pdf")
    if include_pages and pdf.is_file() and shutil.which("pdfinfo"):
        info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True)
        pages = re.search(r"^Pages:\s+(\d+)", info.stdout, re.M)
        if pages:
            print(f"Страниц в последнем собранном PDF: {pages[1]}")


def new(root):
    root.mkdir()
    for folder in ("manuscript/chapters", "assets/illustrations", "editorial"):
        (root / folder).mkdir(parents=True)
    first = "manuscript/chapters/01-start.md"
    (root / first).write_text("# Начало\n\nПервая глава новой книги.\n")
    (root / "README.md").write_text(f"# {root.name}\n\n[Начало]({first})\n")
    data = dict(title=root.name, subtitle="", author="", lang="ru",
                parts=[dict(title="Часть I", chapters=[first])])
    (root / "book.yml").write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    print(root)


def typeset_title(text):
    # Keep short Russian prepositions with the following word in display type.
    return re.sub(r"\b(в|из|и|к|с|от|на|по|о|у|до) ", r"\1" + "\u00a0", text, flags=re.I)


def typeset_table(match):
    table = re.sub(r"align: \([^)]+\)", lambda m: m[0].replace("auto", "left"), match[0])
    if "right,)" in table and "columns: (42.86%, 57.14%)" in table:
        table = table.replace("columns: (42.86%, 57.14%)", "columns: (1fr, 26%)")
    if "[], []" in table:
        table = table.replace("[]", "[#v(13pt)]")
    return table


def build(root, data, edition="author", package=None):
    import pypandoc
    import typst

    check(root, data)
    OUT.mkdir(exist_ok=True)
    def quote(s):
        return json.dumps(s, ensure_ascii=False)

    lines = [TEMPLATE.read_text()]

    def source_path(path):
        # Keep ink drawings at their native resolution. Re-encode large opaque
        # PNGs in the build directory only. SVG diagrams stay vector.
        if (path.suffix == ".png" and path.stat().st_size > 1_000_000
                and shutil.which("sips")):
            with path.open("rb") as stream:
                rgb = stream.read(26)[25:26] == b"\x02"
            if rgb:
                dest = (OUT / path.relative_to(BOOKS)).with_suffix(".jpg")
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists() or dest.stat().st_mtime_ns < path.stat().st_mtime_ns:
                    subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions",
                                    "92", str(path), "--out", str(dest)],
                                   check=True, stdout=subprocess.DEVNULL)
                path = dest
        return "/" + path.relative_to(BOOKS.parent).as_posix()

    def asset(name):
        return quote(source_path(root / name))

    # Classify original assets, before the optional PNG to JPEG conversion.
    scene_dir = (root / data["scene_dir"]).resolve() if data.get("scene_dir") else None
    scenes = {}

    def is_scene(path):
        return scene_dir is not None and path.is_relative_to(scene_dir)

    lines.append(f'#set text(lang: {quote(data["lang"])})')
    author = quote(data.get("author", ""))
    lines.append(f'#set document(title: {quote(data["title"])}, author: {author})')
    display = quote(typeset_title(data["title"]))
    subtitle = quote(typeset_title(data.get("subtitle", "")))
    if edition == "author" and data.get("cover"):
        if data.get("cover_template"):
            lines.append(f'#import {asset(data["cover_template"])}: cover')
        lines.append(f'#cover({asset(data["cover"])}, {display}, {subtitle}, {author})')
    if package:
        # Render the shop image independently so neither it nor its links
        # can become the first page of the manuscript.
        original = "/" + (root / data["cover"]).relative_to(BOOKS.parent).as_posix()
        package.render_cover("\n".join(lines + [
            f'#import {asset(data["cover_template"])}: cover',
            f'#cover({quote(original)}, {display}, {subtitle}, {author}, store: true)',
        ]), BOOKS.parent)
        lines.append("#set page(numbering: none)")
    else:
        lines.append(f'#titlepage({display}, {subtitle}, {author})')
        lines.append('#contents()')
    parts = {p["chapters"][0]: (i, p) for i, p in enumerate(data["parts"], 1)}
    labels = {(root / path).resolve(): f"book-section-{i}"
              for i, (_, path) in enumerate(entries(data))}
    for i, name in enumerate(data.get("appendices", []), 1):
        labels[(root / name).resolve()] = f"appendix-{i}"
    number = 0
    for kind, name in entries(data):
        if name in parts:
            i, part = parts[name]
            art = "none"
            if part.get("image"):
                pic = local(root, root / part["image"])
                art = (f'scene({asset(part["image"])}, opener: true)' if is_scene(pic)
                       else f'image({asset(part["image"])}, width: 100%)')
            lines.append(f'#opener({quote(part["title"])}, {art}, "part-{i}")')
        source = (root / name).read_text()
        title, body = source.split("\n", 1)
        label = labels[(root / name).resolve()]
        options = ""
        if kind == "chapters":
            number += 1
            options = f", n: {number}"
        elif kind == "appendices":
            options = f", n: {data['appendices'].index(name) + 1}, appendix: true"
        back_cover = kind == "back" and Path(name).stem == "back-cover"
        if back_cover and edition == "print":
            continue
        if not back_cover:
            lines.append(f'#section({quote(typeset_title(title[2:]))}, {quote(label)}{options})')

        def rewrite(match):
            image, text, dest = match.groups()
            if image:
                target = local(root, root / Path(name).parent / dest)
                src = source_path(target)
                if is_scene(target):
                    scenes[src] = text
                return f"![{text}]({src})"
            if dest.startswith(("http://", "https://", "mailto:")):
                if package and not package.keep_link(dest):
                    return text
                return match[0]
            if dest.endswith(".md"):
                return f"[{text}](#{labels[(root / Path(name).parent / dest).resolve()]})"
            if ".md#" in dest:
                return f"[{text}](#{dest.split('#')[-1]})"
            return match[0]

        body = LINK.sub(rewrite, body)
        markup = pypandoc.convert_text(body, "typst", format="markdown-raw_attribute-raw_tex-raw_html",
                                        extra_args=["--wrap=none"])
        # Some viewers misinterpret UTF-8 destination names as Latin-1.
        markup = re.sub(r"<(и\d+[а-я])>", lambda m: "<ref-" + m[1].encode().hex() + ">", markup)
        markup = re.sub(r"^- ☐ ", "\n#box(width: 8pt, height: 8pt, stroke: 0.7pt + accent)~",
                        markup, flags=re.M)
        markup = re.sub(r"#table\(.*?\n  \)\]", typeset_table, markup, flags=re.S)
        markup = re.sub(r"^#strong\[(\\\d+\. .+)\]$", r"#block(sticky: true)[#strong[\1]]",
                        markup, flags=re.M)
        if back_cover and package:
            markup = package.about(body)
        elif back_cover:
            intro, _, joke = markup.strip().rpartition("\n\n")
            markup = f"#backcover[\n{intro}\n\n#v(1fr)\n#text(fill: accent, weight: \"bold\")[{joke}]\n]"
        stem = Path(name).stem
        if form := data.get("forms", {}).get(stem):
            intro, heading, rest = markup.partition(f"\n== {form}\n")
            if not heading:
                raise ValueError(f"{name} — отсутствует заголовок бланка «{form}»")
            markup = f"{intro}\n#form[{heading}{rest}\n]"
        if stem in data.get("tight", []):
            markup = f"#compact(tight: true)[\n{markup}\n]"
        elif stem in data.get("compact", []):
            markup = f"#compact[\n{markup}\n]"
        lines.append(markup)
    if scenes:
        # Keep Markdown descriptions as PDF alt text, without visible captions.
        pairs = ", ".join(f"{quote(k)}: {quote(v)}" for k, v in scenes.items())
        lines.insert(1, f"#show: story-figures.with(({pairs},))")
    suffix = "" if edition == "author" else "-" + edition
    source = OUT / (root.name + suffix + ".typ")
    source.write_text("\n\n".join(lines))
    target = package.folder / "book.pdf" if package else source.with_suffix(".pdf")
    binding = os.environ.get("BINDING", "screen") if edition == "author" else edition
    inputs = {"binding": binding,
              "alignment": "left" if data.get("ragged_right") else "justify"}
    target.write_bytes(typst.compile(str(source), root=str(BOOKS.parent), sys_inputs=inputs))
    if target.stat().st_size > 70_000_000:
        print("PDF превышает 70 МБ. Проверьте вес иллюстраций.", file=sys.stderr)
    if not package:
        print(target)


def watch(root):
    stamp = None
    while True:
        current = {p: p.stat().st_mtime_ns for p in [TEMPLATE, *root.rglob("*")] if p.is_file()}
        if current != stamp:
            stamp = current
            try:
                build(root, manifest(root))
            except Exception as exc:
                print(exc, file=sys.stderr)
        time.sleep(1)


def main(action, name):
    if action == "books":
        for path in sorted(BOOKS.glob("*/book.yml")):
            main("book", path.parent.name)
        return
    if not re.fullmatch("[a-z0-9][a-z0-9-]*", name) or (BOOKS / name).is_symlink():
        raise ValueError("Укажите NAME латиницей, цифрами и дефисами")
    root = BOOKS / name
    if action == "book-new":
        return new(root)
    if action == "book-watch":
        return watch(root)
    data = manifest(root)
    stats(root, data, include_pages=action == "book-stats")
    if action == "book-check":
        check(root, data)
    elif action == "book":
        build(root, data)
    elif action == "print":
        build(root, data, "print")
    elif action == "selfpub":
        from selfpub import prepare
        prepare(root, data, OUT, build)


if __name__ == "__main__":
    try:
        main(sys.argv[1], os.environ["NAME"])
    except (OSError, ValueError, KeyError, ImportError, yaml.YAMLError) as exc:
        sys.exit(str(exc))
