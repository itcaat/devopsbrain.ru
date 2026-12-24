"""Local electronic edition. Only the five listed files enter the archive."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile, ZIP_DEFLATED

import pymupdf as pdf
import typst
import yaml

FILES = ("book.pdf", "cover.jpg", "annotation.txt", "metadata.yml", "checklist.md")
WIDTH, HEIGHT = 2400, 3405


class Package:
    def __init__(self, root, folder):
        self.folder = folder
        self.config = yaml.safe_load((root / "selfpub.yml").read_text())
        self.annotation = ""

    def keep_link(self, url):
        dest = urlsplit(url)
        return dest.scheme == "https" and dest.hostname in self.config["source_hosts"]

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

    def about(self, body):
        self.annotation, _, joke = body.strip().rpartition("\n\n")
        if not 70 <= len(self.annotation) <= 1000 or any(x in self.annotation for x in ("@", "://")):
            raise ValueError("Проверьте объём аннотации и отсутствие адресов в ней")
        bio, handle, closing = (json.dumps(s, ensure_ascii=False) for s in
                                (self.config["bio"], self.config["channel"], joke))
        return f'''#section("Об авторе", "about-author")
#text({bio})

#v(4mm)
#text(font: sans, size: 12pt, weight: "bold", fill: accent, {handle})
#v(1fr)
#rule()
#v(4mm)
#block(width: 92%)[
  #set par(leading: .5em)
  #text(14pt, weight: "bold", {closing})
]'''

    def verify(self, data):
        file = self.folder / "book.pdf"
        with pdf.open(file) as doc:
            if len(doc) < 4 or file.stat().st_size > 70_000_000 or doc.needs_pass:
                raise ValueError("Проверьте размер, число страниц и защиту PDF")
            if any(doc.metadata[k] != data[k] for k in ("author", "title")):
                raise ValueError("Автор или название не совпадают с карточкой")
            sections = [row for row in doc.get_toc() if row[0] == 1]
            expected = sum(1 + len(p["chapters"]) for p in data["parts"])
            expected += sum(len(data.get(k, [])) for k in ("front", "appendices", "back"))
            if (len(sections) != expected or sections[0][2] != 1
                    or sections[-1][1:] != ["Об авторе", len(doc)]):
                raise ValueError("Нарушена структура закладок SelfPub")
            chars = 0
            urls = set()
            for page in doc:
                text = page.get_text().strip()
                chars += len(text)
                if not text or "\ufffd" in text:
                    raise ValueError(f"Стр. {page.number + 1} пустая или содержит повреждённый текст")
                if text.count(self.config["channel"]) != int(page.number == len(doc) - 1):
                    raise ValueError("Контакт должен быть только на последней странице")
                for link in page.get_links():
                    if "uri" in link and self.keep_link(link["uri"]):
                        urls.add(link["uri"])
                    elif "uri" in link or not 0 <= link.get("page", -1) < len(doc):
                        raise ValueError(f"Проверьте ссылку на стр. {page.number + 1}: {link}")
            if chars < 4000:
                raise ValueError("В книге меньше 4000 знаков")
            print(f"SelfPub — {len(doc)} стр., {len(sections)} разделов, "
                  f"{len(urls)} адресов источников. Аннотация — {len(self.annotation)} знаков.")

    def extras(self, root, data):
        if not self.annotation:
            raise ValueError("В манифесте нет back-cover.md для аннотации")
        meta = {k: data[k] for k in ("title", "subtitle", "author", "lang")}
        for key in ("genres_suggested", "tags_suggested"):
            meta[key] = self.config[key]
        meta.update(age_rating=None, price=None, license=None)
        (self.folder / "metadata.yml").write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True))
        (self.folder / "annotation.txt").write_text(self.annotation + "\n")
        (self.folder / "checklist.md").write_text((root / "editorial/selfpub-checklist.md").read_text())


def prepare(root, data, out, build):
    out.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        package = Package(root, Path(tmp))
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
