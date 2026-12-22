#!/usr/bin/env python3
"""
Build the static previews of every theme release, for GitHub Pages.

Usage::

    pip install "django-mcms>=0.4.0"
    python scripts/build_previews.py --output _site
    python scripts/build_previews.py --output _site --package DIR   # one local package

For each release, in a fresh database and plugin folder: the package is
installed with MCMS, with the plugins it needs (from the plugin store), its
starter is loaded into site 1 (published, with the theme in use), and
every starter page is rendered by MCMS exactly as a site would serve it. The
pages are written as static files::

    <output>/previews/<identifier>/<version>/index.html     (the first page)
    <output>/previews/<identifier>/<version>/<page>.html    (each page)
    <output>/previews/assets/...                            (scripts and styles)
    <output>/index.html                                     (a list of the themes)

Links between starter pages point at the other files; other site links are
disabled. MCMS shows ``previews/<identifier>/<version>/index.html`` in its
preview before installing, and the screenshots (``screenshot_previews.py``)
are taken from it.

A release that fails to build is reported and left out. The script then
exits with an error, unless ``--allow-failures`` (the publishing workflow):
the other themes' previews are still published, and the failures are
listed in ``previews/failures.json`` and as warnings on the workflow run.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import posixpath
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from check_index import ROOT, Problem, archive_url, download, load_index
from mcms_setup import setup

ATTRIBUTE = re.compile(r'(?P<name>\b(?:href|src|action|poster))=(?P<quote>["\'])(?P<url>/[^"\']*)(?P=quote)')
SRCSET = re.compile(r'\bsrcset=(["\'])([^"\']*)\1')
CSS_URL = re.compile(r'url\(\s*(["\']?)(?P<url>[^)"\']+)\1\s*\)')
JS_IMPORT = re.compile(r'(?:\bfrom\s*|\bimport\s*\(?\s*)(["\'])(?P<url>\.{1,2}/[^"\']+)\1')
ORIGIN = "http://testserver"


@dataclass
class Built:
    identifier: str
    name: str
    description: str
    version: str
    pages: list[tuple[str, str]] = field(default_factory=list)


def page_file(path: str) -> str:
    """'/' → 'index.html', '/about/' → 'about.html', '/a/b/' → 'a-b.html'."""
    stripped = path.strip("/")
    return "index.html" if not stripped else stripped.replace("/", "-") + ".html"


class Assets:
    """Copies the scripts, styles and images a page uses into ``<output>/previews/assets``."""

    def __init__(self, root: Path) -> None:
        from django.test import Client

        self.root = root
        self.client = Client()
        self.done: set[str] = set()

    def fetch(self, url: str) -> bytes | None:
        """The bytes MCMS (or the static files finders) serve at ``url``."""
        from django.conf import settings
        from django.contrib.staticfiles import finders

        if url.startswith(settings.STATIC_URL):
            found = finders.find(url[len(settings.STATIC_URL) :])
            if isinstance(found, list):
                found = found[0] if found else None
            return Path(found).read_bytes() if found else None
        response = self.client.get(url)
        if response.status_code != 200:
            return None
        return b"".join(response) if response.streaming else response.content

    def add(self, url: str) -> str | None:
        """Copy ``url`` (a root-relative path) and what it loads; return its file path."""
        clean = url.split("#", 1)[0].split("?", 1)[0]
        target = "previews/assets" + clean
        if clean in self.done:
            return target
        content = self.fetch(clean)
        if content is None:
            return None
        self.done.add(clean)
        destination = self.root / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        if clean.endswith((".js", ".mjs", ".css")):
            text = content.decode("utf-8", errors="replace")
            pattern = JS_IMPORT if not clean.endswith(".css") else CSS_URL
            for match in pattern.finditer(text):
                reference = match.group("url")
                if reference.startswith(("data:", "http:", "https:", "#")):
                    continue
                absolute = (
                    reference
                    if reference.startswith("/")
                    else posixpath.normpath(posixpath.join(posixpath.dirname(clean), reference))
                )
                self.add(absolute)
        return target


def rewrite(text: str, here: str, pages: dict[str, str], assets: Assets) -> str:
    """Make a rendered page work as a static file at ``previews/<here>``."""
    text = text.replace(ORIGIN + "/", "/")

    def relative(target: str) -> str:
        return posixpath.relpath(target, posixpath.dirname(here))

    def local(url: str, attribute: str) -> str:
        path, _, fragment = url.partition("#")
        fragment = f"#{fragment}" if fragment else ""
        if attribute in ("href", "action") and path.split("?", 1)[0] in pages:
            return relative(posixpath.join(posixpath.dirname(here), pages[path.split("?", 1)[0]])) + fragment
        if attribute == "href" and not path.split("?", 1)[0].endswith(
            (".css", ".js", ".ico", ".png", ".svg", ".webp", ".jpg", ".woff2")
        ):
            return fragment or "#"
        copied = assets.add(path)
        return relative(copied) + fragment if copied else url

    def attribute(match: re.Match[str]) -> str:
        name, quote, url = match.group("name"), match.group("quote"), html.unescape(match.group("url"))
        if url.startswith("//"):
            return match.group(0)
        return f"{name}={quote}{html.escape(local(url, name))}{quote}"

    def srcset(match: re.Match[str]) -> str:
        quote, value = match.groups()
        parts = []
        for candidate in value.split(","):
            bits = candidate.strip().split(maxsplit=1)
            if bits and bits[0].startswith("/") and not bits[0].startswith("//"):
                bits[0] = local(bits[0], "src")
            parts.append(" ".join(bits))
        return f"srcset={quote}{', '.join(parts)}{quote}"

    def css_url(match: re.Match[str]) -> str:
        url = match.group("url")
        if url.startswith("/") and not url.startswith("//"):
            return f'url("{local(url, "src")}")'
        return match.group(0)

    text = ATTRIBUTE.sub(attribute, text)
    text = SRCSET.sub(srcset, text)
    text = re.sub(r"<style\b[^>]*>.*?</style>", lambda m: CSS_URL.sub(css_url, m.group(0)), text, flags=re.S)
    # The canonical link names the real site, which a preview is not.
    return re.sub(r'<link rel="canonical"[^>]*>\n?', "", text)


def reset_database() -> None:
    from django.contrib.sites.models import Site
    from django.core.cache import cache
    from django.core.management import call_command

    call_command("flush", interactive=False, verbosity=0)
    cache.clear()
    Site.objects.update_or_create(id=1, defaults={"domain": "testserver", "name": "Preview"})


def build_release(package: Any, root: Path, assets: Assets) -> Built:
    """Install ``package`` (and its plugins) afresh and write its preview pages."""
    import tempfile

    from django.test import override_settings

    with (
        tempfile.TemporaryDirectory(prefix="mcms-plugins-") as plugins,
        override_settings(MCMS_PLUGINS_ROOT=Path(plugins)),
    ):
        return _build_release(package, root, assets)


def _build_release(package: Any, root: Path, assets: Assets) -> Built:
    from mcms.themestore.manager import install_package, load_starter

    reset_database()
    install = install_package(package, installed_by="theme store previews", with_plugins=True)
    load_starter(install, 1, use_theme=True, publish=True)
    folder = f"previews/{package.identifier}/{package.version}"
    starter_pages = list(package.pages)
    files = {page.path: page_file(page.path) for page in starter_pages}
    if starter_pages and files[starter_pages[0].path] != "index.html":
        # The first page is always index.html (what MCMS's preview opens).
        files = {path: name for path, name in files.items() if name != "index.html"}
        files[starter_pages[0].path] = "index.html"
    built = Built(package.identifier, package.name, package.description, package.version)
    client = assets.client
    for page in starter_pages:
        response = client.get(page.path)
        if response.status_code != 200:
            raise Problem(f"{page.path} answered {response.status_code}")
        here = f"{folder}/{files[page.path]}"
        text = rewrite(response.content.decode("utf-8"), here, {p: f for p, f in files.items()}, assets)
        (root / here).parent.mkdir(parents=True, exist_ok=True)
        (root / here).write_text(text, "utf-8")
        built.pages.append((page.title, files[page.path]))
    return built


def write_index(root: Path, built: list[Built], source_url: str) -> None:
    """A plain page listing the themes and their previews."""
    from mcms.themestore.store import version_key

    themes: dict[str, list[Built]] = {}
    for item in built:
        themes.setdefault(item.identifier, []).append(item)
    rows = []
    for identifier, releases in sorted(themes.items()):
        releases.sort(key=lambda item: version_key(item.version), reverse=True)
        latest = releases[0]
        base = f"previews/{identifier}/{latest.version}"
        links = " · ".join(f'<a href="{base}/{html.escape(f)}">{html.escape(t)}</a>' for t, f in latest.pages)
        older = ", ".join(
            f'<a href="previews/{identifier}/{r.version}/index.html">{r.version}</a>' for r in releases[1:]
        )
        rows.append(
            f'<article><a class="shot" href="{base}/index.html">'
            f'<img src="{base}/desktop.png" alt="" loading="lazy" width="1280" height="800"></a>'
            f"<h2>{html.escape(latest.name)} <small>{latest.version}</small></h2>"
            f"<p>{html.escape(latest.description)}</p><p>{links}</p>"
            + (f"<p class='older'>Earlier: {older}</p>" if older else "")
            + f"<p><code>python manage.py mcms_theme install-store {identifier}</code></p></article>"
        )
    (root / "index.html").write_text(
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>MCMS theme store</title><style>"
        "body{font:16px/1.5 system-ui,sans-serif;margin:0 auto;max-width:72rem;padding:2rem 1.5rem;color:#1a1a1a}"
        "main{display:grid;gap:2rem;grid-template-columns:repeat(auto-fill,minmax(20rem,1fr))}"
        "article img{width:100%;height:auto;border:1px solid #ddd;border-radius:.5rem;display:block}"
        "h2{margin:.75rem 0 0;font-size:1.25rem}small{color:#666;font-weight:400}"
        "code{white-space:nowrap;font-size:.8rem;background:#f3f3f3;padding:.1rem .3rem;border-radius:.25rem}"
        ".older{font-size:.9rem;color:#555}"
        "</style></head><body><h1>MCMS theme store</h1>"
        "<p>Themes for <a href='https://github.com/7th-Pixel-Studio/django-mcms'>django-mcms</a>, "
        "reviewed by 7th Pixel Studio. Install them from <b>MCMS Theme store</b> in the admin. "
        "These previews are built by MCMS from each release's starter. "
        f"<a href='{html.escape(source_url)}'>Source</a>.</p>"
        f"<main>{''.join(rows) or '<p>No themes are listed yet.</p>'}</main></body></html>\n",
        "utf-8",
    )
    (root / ".nojekyll").write_text("")
    (root / "previews" / "manifest.json").write_text(
        json.dumps(
            [{"identifier": b.identifier, "version": b.version, "pages": [f for _, f in b.pages]} for b in built],
            indent=2,
        )
        + "\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--output", default="_site", help="Folder to write (emptied first).")
    parser.add_argument(
        "--package", action="append", metavar="DIR", help="Build a local package folder instead of the index."
    )
    parser.add_argument("--index", default=str(ROOT / "index.json"))
    parser.add_argument(
        "--allow-failures",
        action="store_true",
        help="Exit without an error when some releases fail (the others are written).",
    )
    options = parser.parse_args(argv)
    setup(migrate=True)
    from mcms.themestore.package import check_package, read_folder, read_zip

    root = Path(options.output)
    if root.exists():
        shutil.rmtree(root)
    (root / "previews").mkdir(parents=True)
    assets = Assets(root)

    sources: list[tuple[str, Any]] = []
    if options.package:
        sources = [(folder, lambda folder=folder: read_folder(Path(folder))) for folder in options.package]
    else:
        for identifier, release in load_index(options.index):
            sources.append(
                (
                    f"{identifier} {release['version']}",
                    lambda r=release: read_zip(download(archive_url(r)), str(r.get("path", ""))),
                )
            )

    built: list[Built] = []
    failures: list[dict[str, str]] = []
    for name, read in sources:
        try:
            item = build_release(check_package(read()), root, assets)
        except Exception as error:  # one theme never stops the others
            failures.append({"release": name, "error": str(error)})
            print(f"error: {name}: {error}", file=sys.stderr)
            if os.environ.get("GITHUB_ACTIONS"):
                print(f"::warning title=Preview not built::{name}: {error}")
            continue
        built.append(item)
        print(f"{item.identifier} {item.version}: {len(item.pages)} page(s)")
    write_index(root, built, "https://github.com/7th-Pixel-Studio/mcms-theme-store")
    (root / "previews" / "failures.json").write_text(json.dumps(failures, indent=2) + "\n")
    print(f"{len(built)} preview(s) in {root}; {len(assets.done)} asset(s); {len(failures)} failed")
    return 1 if failures and not options.allow_failures else 0


if __name__ == "__main__":
    sys.exit(main())
