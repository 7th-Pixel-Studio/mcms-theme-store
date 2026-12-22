"""Tests of the store's scripts that need no MCMS (run: python -m unittest)."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from typing import Any, ClassVar
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import build_previews  # noqa: E402
import check_index  # noqa: E402

COMMIT = "0123456789abcdef0123456789abcdef01234567"


def release(**changes: Any) -> dict[str, Any]:
    return {
        "version": "1.0.0",
        "repository": "someone/mcms-themes",
        "commit": COMMIT,
        "path": "harbour",
        "sha256": "a" * 64,
        "requires_mcms": ">=0.4.0",
        **changes,
    }


def index(*releases: dict[str, Any], identifier: str = "harbour") -> dict[str, Any]:
    return {
        "format": 1,
        "themes": [
            {
                "identifier": identifier,
                "name": "Harbour",
                "description": "A calm blue theme.",
                "author": "Someone",
                "releases": list(releases),
            }
        ],
    }


def package_files(**changes: Any) -> dict[str, bytes]:
    manifest = {
        "mcms_theme_package": 1,
        "identifier": "harbour",
        "name": "Harbour",
        "version": "1.0.0",
        "requires_mcms": ">=0.4.0",
        "theme": "theme.json",
        "layouts": [{"identifier": "main", "name": "Main", "file": "layouts/main.json"}],
        "pages": [
            {
                "identifier": "home",
                "title": "Home",
                "slug": "home",
                "path": "/",
                "layout": "main",
                "file": "pages/home.json",
            }
        ],
        **changes,
    }
    return {
        "manifest.json": json.dumps(manifest).encode(),
        "theme.json": b"{}",
        "layouts/main.json": b"{}",
        "pages/home.json": b"{}",
    }


class StructureTests(unittest.TestCase):
    def test_the_published_index_is_valid(self) -> None:
        data = json.loads((SCRIPTS.parent / "index.json").read_text("utf-8"))
        check_index.check_structure(data)

    def test_a_valid_release(self) -> None:
        self.assertEqual(len(check_index.check_structure(index(release()))), 1)

    def test_invalid_releases(self) -> None:
        for change in (
            {"commit": "main"},
            {"repository": "not a repo"},
            {"sha256": "short"},
            {"version": "1.0"},
            {"requires_mcms": "0.4"},
            {"requires_mcms": "~=0.4.0"},
            {"preview": "https://example.com"},
        ):
            with self.subTest(change=change), self.assertRaises(check_index.Problem):
                check_index.check_structure(index(release(**change)))

    def test_requirements(self) -> None:
        for text in ("", ">=0.4.0", ">=0.4.0, <1.0.0", "==1.2.3"):
            with self.subTest(text=text):
                self.assertTrue(check_index.valid_requirement(text))

    def test_invalid_identifiers(self) -> None:
        for identifier in ("Harbour", "-harbour", "har_bour", ""):
            with self.subTest(identifier=identifier), self.assertRaises(check_index.Problem):
                check_index.check_structure(index(release(), identifier=identifier))

    def test_unsafe_paths_and_duplicates(self) -> None:
        with self.assertRaises(check_index.Problem):
            check_index.check_structure(index(release(path="../x")))
        with self.assertRaises(check_index.Problem):
            check_index.check_structure(index(release(), release()))
        with self.assertRaises(check_index.Problem):
            check_index.check_structure({"format": 2, "themes": []})
        with self.assertRaises(check_index.Problem):
            check_index.check_structure({"format": 1, "plugins": []})


class PackageTests(unittest.TestCase):
    def test_digest_formula(self) -> None:
        files = package_files()
        expected = hashlib.sha256()
        for path in sorted(files):
            expected.update(path.encode() + b"\x00")
            expected.update(hashlib.sha256(files[path]).digest())
        self.assertEqual(check_index.digest(files), expected.hexdigest())

    def test_folder_files_leave_out_clutter(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            for name, content in package_files().items():
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(content)
            (folder / ".DS_Store").write_text("x")
            (folder / ".git").mkdir()
            (folder / ".git" / "config").write_text("x")
            self.assertEqual(check_index.folder_files(folder), package_files())

    def test_listed_and_documentation_files(self) -> None:
        check_index.check_files({**package_files(), "README.md": b"Read me", "LICENSE": b"BSD"})

    def test_unlisted_and_missing_files_are_refused(self) -> None:
        with self.assertRaisesRegex(check_index.Problem, "not listed"):
            check_index.check_files({**package_files(), "server.py": b"import os"})
        files = package_files()
        del files["pages/home.json"]
        with self.assertRaisesRegex(check_index.Problem, "missing"):
            check_index.check_files(files)

    def test_not_a_theme_package(self) -> None:
        with self.assertRaisesRegex(check_index.Problem, "theme package"):
            check_index.check_files(package_files(mcms_theme_package=2))
        with self.assertRaisesRegex(check_index.Problem, "set the release's path"):
            check_index.check_files({f"harbour/{name}": data for name, data in package_files().items()})

    def test_sections_templates_and_plugins(self) -> None:
        files = package_files(
            sections=[{"identifier": "newsletter", "name": "Newsletter", "file": "sections/newsletter.json"}],
            templates=[{"identifier": "hero", "name": "Hero", "kind": "section", "file": "templates/hero.json"}],
            plugins=[{"identifier": "gallery", "requires": ">=1.0.0"}],
        )
        files["sections/newsletter.json"] = b"{}"
        files["templates/hero.json"] = b"{}"
        check_index.check_files(files)
        good = release(sha256=check_index.digest(files), plugins=["gallery"])
        check_index.check_release("harbour", good, files)
        with self.assertRaisesRegex(check_index.Problem, "plugins"):
            check_index.check_release("harbour", {**good, "plugins": ["tabs"]}, files)
        with self.assertRaises(check_index.Problem):
            check_index.check_structure(index(release(plugins=["Gallery"])))

    def test_check_release(self) -> None:
        files = package_files()
        good = release(sha256=check_index.digest(files))
        check_index.check_release("harbour", good, files)
        for identifier, changed, message in (
            ("other", good, "the index says other"),
            ("harbour", {**good, "version": "1.0.1"}, "1.0.1"),
            ("harbour", {**good, "requires_mcms": ">=0.5.0"}, "requires MCMS"),
            ("harbour", {**good, "sha256": "b" * 64}, "digest"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(check_index.Problem, message):
                check_index.check_release(identifier, changed, files)

    def test_github_archives(self) -> None:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(f"mcms-themes-{COMMIT}/README.md", "The collection")
            for name, content in package_files().items():
                archive.writestr(f"mcms-themes-{COMMIT}/harbour/{name}", content)
        self.assertEqual(check_index.zip_files(buffer.getvalue(), "harbour"), package_files())
        with self.assertRaisesRegex(check_index.Problem, "no folder"):
            check_index.zip_files(buffer.getvalue(), "lighthouse")

    def test_unsafe_archives(self) -> None:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("../evil.json", "{}")
        with self.assertRaisesRegex(check_index.Problem, "unsafe"):
            check_index.zip_files(buffer.getvalue())


class DownloadTests(unittest.TestCase):
    def test_a_missing_commit_is_explained(self) -> None:
        missing = urllib.error.HTTPError("https://codeload.github.com/x/y/zip/0", 404, "Not Found", {}, io.BytesIO())  # type: ignore[arg-type]
        with (
            mock.patch("urllib.request.urlopen", side_effect=missing),
            self.assertRaisesRegex(check_index.Problem, "public"),
        ):
            check_index.download("https://codeload.github.com/x/y/zip/0")


class FakeAssets:
    def __init__(self) -> None:
        self.added: list[str] = []

    def add(self, url: str) -> str | None:
        self.added.append(url)
        return None if url.startswith("/media/missing") else "previews/assets" + url.split("?")[0]


class PreviewTests(unittest.TestCase):
    PAGES: ClassVar[dict[str, str]] = {"/": "index.html", "/about/": "about.html", "/contact/": "contact.html"}

    def rewrite(self, text: str, assets: FakeAssets | None = None) -> str:
        return build_previews.rewrite(text, "previews/harbour/1.0.0/about.html", self.PAGES, assets or FakeAssets())  # type: ignore[arg-type]

    def test_page_files(self) -> None:
        self.assertEqual(build_previews.page_file("/"), "index.html")
        self.assertEqual(build_previews.page_file("/about/"), "about.html")
        self.assertEqual(build_previews.page_file("/a/b/"), "a-b.html")

    def test_links_between_starter_pages(self) -> None:
        text = self.rewrite(
            '<a href="/">Home</a><a href="/contact/#form">Contact</a><a href="http://testserver/about/">Us</a>'
        )
        self.assertEqual(
            text, '<a href="index.html">Home</a><a href="contact.html#form">Contact</a><a href="about.html">Us</a>'
        )

    def test_other_site_links_are_disabled(self) -> None:
        text = self.rewrite(
            '<a href="/sitemap.xml">Sitemap</a><a href="#top">Top</a><a href="https://example.com/">Out</a>'
        )
        self.assertEqual(text, '<a href="#">Sitemap</a><a href="#top">Top</a><a href="https://example.com/">Out</a>')

    def test_assets_are_copied_and_relative(self) -> None:
        assets = FakeAssets()
        text = self.rewrite(
            '<script src="/static/mcms/plugin_settings.js" defer></script>'
            '<link rel="stylesheet" href="/_mcms/plugins/tabs/1.0.0/css/tabs.css">'
            '<img src="/media/mcms/a.webp" srcset="/media/mcms/a-480.webp 480w, /media/mcms/a.webp 960w" alt="">'
            "<style>.x{background:url(/media/mcms/b.png)}</style>",
            assets,
        )
        self.assertIn('src="../../assets/static/mcms/plugin_settings.js"', text)
        self.assertIn('href="../../assets/_mcms/plugins/tabs/1.0.0/css/tabs.css"', text)
        self.assertIn('srcset="../../assets/media/mcms/a-480.webp 480w, ../../assets/media/mcms/a.webp 960w"', text)
        self.assertIn('url("../../assets/media/mcms/b.png")', text)
        self.assertIn("/_mcms/plugins/tabs/1.0.0/css/tabs.css", assets.added)

    def test_missing_assets_keep_their_url(self) -> None:
        self.assertIn('src="/media/missing.png"', self.rewrite('<img src="/media/missing.png" alt="">'))

    def test_the_canonical_link_is_removed(self) -> None:
        self.assertEqual(self.rewrite('<link rel="canonical" href="http://testserver/about/">\n<p>x</p>'), "<p>x</p>")


if __name__ == "__main__":
    unittest.main()
