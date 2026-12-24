"""Integration tests in an empty checkout. No installed Codex skills required."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

import pymupdf
import yaml

BOOKS = Path(__file__).resolve().parents[1]


class BookTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.books = self.root / "books"
        shutil.copytree(BOOKS / "templates", self.books / "templates")
        shutil.copy(BOOKS.parent / "Makefile", self.root)
        for file in [BOOKS / "README.md", *BOOKS.glob("*.py")]:
            shutil.copy(file, self.books)

    def make(self, action, name="demo", fail=False, **variables):
        env = os.environ.copy()
        for key in ("TITLE", "AUTHOR", "MAKEFLAGS", "MAKEOVERRIDES", "MFLAGS"):
            env.pop(key, None)
        command = ["make", action, f"NAME={name}", f"PYTHON={sys.executable}"]
        result = subprocess.run(
            command + [f"{k}={v}" for k, v in variables.items()],
            cwd=self.root,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode != 0, fail, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_scaffold(self):
        self.make("book-new")
        folder = self.books / "demo"
        for path in (
            "BOOK_BRIEF.md",
            "book.yml",
            "selfpub.yml",
            "editorial/characters.md",
            "editorial/continuity.md",
            "editorial/progress.md",
            "editorial/story-map.yml",
            "editorial/story-map.html",
            "editorial/story-map.svg",
            "editorial/selfpub-checklist.md",
        ):
            self.assertTrue((folder / path).is_file(), path)
        self.make("book-check")
        self.assertFalse((self.root / "dist").exists())
        self.assertIn("author", self.make("selfpub", fail=True))
        self.make("pdf")
        self.make("print")
        self.assertTrue((self.root / "dist/demo.pdf").is_file())
        self.assertTrue((self.root / "dist/demo-print.pdf").is_file())
        first = folder / "manuscript/chapters/01-start.md"
        first.write_text("# Сохранить\n\nАвторский текст.\n")
        self.make("book-new", fail=True)
        self.assertIn("Авторский текст", first.read_text())
        self.make("book-new", "../outside", fail=True)

    def test_dynamic_map(self):
        self.make("book-new", TITLE="Ветер & море")
        root = self.books / "demo"
        book = yaml.safe_load((root / "book.yml").read_text())
        base = root / "editorial/story-map"
        raw = base.with_suffix(".html").read_text()
        self.assertIn("Ветер &amp; море", raw)
        self.assertNotIn("Саша", raw)
        sections = {}
        stops = {}
        for n in range(1, 38):
            key = "chapters/01-start" if n == 1 else f"chapters/{n:02}-day"
            if n > 1:
                path = f"manuscript/{key}.md"
                (root / path).write_text(f"# День {n}\n\nВ пути {n} дней.")
                book["parts"][0]["chapters"].append(path)
            stops[key] = f"День {n}"
        key = "appendices/01-port"
        book["appendices"] = [f"manuscript/{key}.md"]
        (root / book["appendices"][0]).write_text("# Порт\n\nПлан причала.")
        sections[key] = {"practice": ["chapters/01-start", "chapters/37-day"]}
        sections["chapters/01-start"] = {"people": ["Аня"], "summary": "Тест </script> & <tag>"}
        mapping = {
            "sections": sections,
            "routes": [{"name": "Море", "stops": stops}],
            "extra": [{"from": "chapters/01-start", "to": "chapters/37-day", "title": "Берег"}],
        }
        (root / "book.yml").write_text(yaml.safe_dump(book, allow_unicode=True))
        base.with_suffix(".yml").write_text(yaml.safe_dump(mapping, allow_unicode=True))
        self.make("book-map")
        html = base.with_suffix(".html").read_text()
        self.assertEqual(html.count("</script>"), 1)
        payload = json.JSONDecoder().raw_decode(html.split("practice:P}=", 1)[1])[0]
        self.assertEqual(payload["practice"], [[0, 36]])
        self.assertEqual(payload["extra"][0][:2], [0, 36])
        self.assertEqual(payload["chapters"][0]["label"], "Глава 1")
        self.assertEqual(payload["chapters"][-1]["label"], "Приложение 1")
        svg = ElementTree.parse(base.with_suffix(".svg"))
        self.assertEqual(len(svg.findall(".//*[@data-chapter]")), 37)
        stops["chapters/99-missing"] = "Остров"
        base.with_suffix(".yml").write_text(yaml.safe_dump(mapping))
        self.assertIn("99-missing", self.make("book-check", fail=True))
        self.make("book-map", fail=True)
        self.assertEqual(base.with_suffix(".html").read_text(), html)

    def test_independent_editions(self):
        for name, title in (("one", "Хлеб и каникулы"), ("two", "Ветер с моря")):
            self.make("book-new", name, TITLE=title, AUTHOR="Имя Фамилия")
            root = self.books / name
            (root / "manuscript/chapters/01-start.md").write_text(
                "# Утро\n\n"
                + "\n\n".join(
                    f"День {i}. До начала смены ещё полчаса. Самое время вспомнить, где остались ключи."
                    for i in range(70)
                )
            )
            profile = root / "selfpub.yml"
            annotation = f"«{title}». Сколько раз можно забыть ключи от одной двери? Герой решил вести дневник, чтобы выяснить это."
            profile.write_text(
                yaml.safe_dump({"annotation": annotation, "bio": "Пишу книги." if name == "two" else ""})
            )
            self.make("selfpub", name)
            dest = self.root / "dist" / name
            archive = dest / "selfpub.zip"
            with ZipFile(archive) as z:
                self.assertEqual(
                    set(z.namelist()),
                    {"annotation.txt", "metadata.yml", "book.pdf", "cover.jpg", "checklist.md"},
                )
                for f in z.namelist():
                    self.assertEqual(z.read(f), (dest / "selfpub" / f).read_bytes())
                self.assertEqual(z.read("annotation.txt").decode().strip(), annotation)
                with pymupdf.open(stream=z.read("book.pdf"), filetype="pdf") as doc:
                    self.assertEqual(doc.metadata["title"], title)
                    self.assertEqual(doc.get_toc()[-1][1] == "Об авторе", name == "two")
            if name == "one":
                first = archive.read_bytes()
        self.assertEqual(first, (self.root / "dist/one/selfpub.zip").read_bytes())
        last = archive.read_bytes()
        profile.write_text("annotation: Коротко")
        self.make("selfpub", "two", fail=True)
        self.assertEqual(last, archive.read_bytes())
