"""Local electronic edition. Only the five listed files enter the archive."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

import pymupdf as pdf
import typst
import yaml

FILES = ("book.pdf", "cover.jpg", "annotation.txt", "metadata.yml", "checklist.md")
WIDTH, HEIGHT = 2400, 3405


class Package:
    def __init__(self, root, folder, data):
        self.folder = folder
        self.config = yaml.safe_load((root / "selfpub.yml").read_text()) or {}
        if not (data.get("author") or "").strip():
            raise ValueError("Для SelfPub укажите author в book.yml")
        self.annotation = (self.config.get("annotation") or "").strip()
        self.closing = ""
        if self.config.get("annotation_from_back"):
            back = next((p for p in data.get("back", []) if Path(p).stem == "back-cover"), None)
            if not back or not (root / back).resolve().is_relative_to(root):
                raise ValueError("Для annotation_from_back укажите back-cover.md в book.yml")
            body = (root / back).read_text().split("\n", 1)[-1].strip()
            self.annotation, _, self.closing = body.rpartition("\n\n")
        if not 70 <= len(self.annotation) <= 1000 or any(x in self.annotation for x in ("@", "://")):
            raise ValueError("В selfpub.yml нужна аннотация от 70 до 1000 знаков без адресов")
        self.channel = (self.config.get("channel") or "").strip()
        self.bio = (self.config.get("bio") or "").strip()
        self.has_about = bool(self.bio or self.channel or self.closing)

    def keep_link(self, url):
        dest = urlsplit(url)
        return dest.scheme == "https" and dest.hostname in self.config.get("source_hosts", [])

    def render_cover(self, markup, project):
        content = typst.compile(markup.encode(), root=str(project), sys_inputs={"alignment": "left"})
        with pdf.open(stream=content, filetype="pdf") as doc:
            page = doc[0]
            if len(doc) != 1 or page.get_links() or not page.get_text().strip():
                raise ValueError("Проверьте текст, ссылки и число страниц обложки")
            scale = pdf.Matrix(WIDTH / page.rect.width, HEIGHT / page.rect.height)
            safe = pdf.Rect(286, 283.5, 2114, 3121.5)
            for word in page.get_text("words"):
                if not safe.contains(pdf.Rect(word[:4]) * scale):
                    raise ValueError(f"За безопасной зоной обложки: {word[4]}")
            image = page.get_pixmap(matrix=scale, colorspace=pdf.csRGB, alpha=False)
            path = self.folder / "cover.jpg"
            image.save(str(path), jpg_quality=94)
        check = pdf.Pixmap(str(path))
        if (check.width, check.height, check.n) != (WIDTH, HEIGHT, 3) or path.stat().st_size > 5_000_000:
            raise ValueError(f"Проверьте размер и цвет обложки: {check.width} × {check.height}, {check.n}")

    def about(self):
        def quote(value):
            return json.dumps(value, ensure_ascii=False)

        blocks = ['#section("Об авторе", "about-author")']
        if self.bio:
            blocks.append(f"#text({quote(self.bio)})")
        if self.channel:
            blocks.append(
                f'#v(4mm)\n#text(font: sans, size: 12pt, weight: "bold", fill: accent, {quote(self.channel)})'
            )
        if self.closing:
            blocks.append(f"""#v(1fr)
#rule()
#v(4mm)
#block(width: 92%)[
  #set par(leading: .5em)
  #text(14pt, weight: "bold", {quote(self.closing)})
]""")
        return "\n\n".join(blocks)

    def verify(self, data):
        file = self.folder / "book.pdf"
        with pdf.open(file) as doc:
            if len(doc) < 4 or file.stat().st_size > 70_000_000 or doc.needs_pass:
                raise ValueError("Проверьте размер, число страниц и защиту PDF")
            if any(doc.metadata[k] != data[k] for k in ("author", "title")):
                raise ValueError("Автор или название не совпадают с карточкой")
            sections = [row for row in doc.get_toc() if row[0] == 1]
            expected = sum(1 + len(p["chapters"]) for p in data["parts"])
            expected += sum(len(data.get(k, [])) for k in ("front", "appendices"))
            expected += sum(Path(p).stem != "back-cover" for p in data.get("back", []))
            expected += int(self.has_about)
            if (
                len(sections) != expected
                or sections[0][2] != 1
                or (self.has_about and sections[-1][1:] != ["Об авторе", len(doc)])
            ):
                raise ValueError("Нарушена структура закладок SelfPub")
            chars = 0
            urls = set()
            for page in doc:
                text = page.get_text().strip()
                chars += len(text)
                if not text or "\ufffd" in text:
                    raise ValueError(f"Стр. {page.number + 1} пустая или содержит повреждённый текст")
                if self.channel and text.count(self.channel) != int(page.number == len(doc) - 1):
                    raise ValueError("Контакт должен быть только на последней странице")
                for link in page.get_links():
                    if "uri" in link and self.keep_link(link["uri"]):
                        urls.add(link["uri"])
                    elif "uri" in link or not 0 <= link.get("page", -1) < len(doc):
                        raise ValueError(f"Проверьте ссылку на стр. {page.number + 1}: {link}")
            if chars < 4000:
                raise ValueError("В книге меньше 4000 знаков")
            print(
                f"SelfPub — {len(doc)} стр., {len(sections)} разделов, "
                f"{len(urls)} адресов источников. Аннотация — {len(self.annotation)} знаков."
            )

    def extras(self, root, data):
        meta = {k: data.get(k, "") for k in ("title", "subtitle", "author", "lang")}
        for key in ("genres_suggested", "tags_suggested"):
            meta[key] = self.config.get(key, [])
        meta.update({key: self.config.get(key) for key in ("age_rating", "price", "license")})
        (self.folder / "metadata.yml").write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True))
        (self.folder / "annotation.txt").write_text(self.annotation + "\n")
        (self.folder / "checklist.md").write_text((root / "editorial/selfpub-checklist.md").read_text())


def prepare(root, data, out, build):
    out = out / root.name
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        package = Package(root, Path(tmp), data)
        build(root, data, "selfpub", package)
        package.extras(root, data)
        package.verify(data)
        archive = package.folder / "selfpub.zip"
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as z:
            for name in FILES:
                z.write(package.folder / name, name)
        dest = out / "selfpub"
        dest.mkdir(exist_ok=True)
        for name in FILES:
            (package.folder / name).replace(dest / name)
        print(dest, archive.replace(out / archive.name), sep="\n")
