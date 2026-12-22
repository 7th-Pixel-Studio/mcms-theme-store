#!/usr/bin/env python3
"""
Check the theme store index, and that every release is what it claims to be.

Usage::

    python scripts/check_index.py              # check index.json, download releases
    python scripts/check_index.py --offline    # only the structure (no downloads)
    python scripts/check_index.py --digest DIR # print the digest of a theme folder

For each release the pinned commit is downloaded from codeload.github.com, the
package's folder is found, and these must hold:

* ``manifest.json`` is a theme package (``"mcms_theme_package": 1``) with the
  release's identifier, version and ``requires_mcms`` (and, when the release
  lists ``plugins``, the same plugins);
* the folder holds only ``manifest.json``, the files it lists and README,
  LICENSE or CHANGELOG files;
* the digest of the files equals the release's ``sha256``.

The full content check (the theme, layouts, pages, images and credits) needs
MCMS itself: see ``scripts/check_packages.py``.

The digest must stay identical to ``mcms.themestore.package.package_digest``:
SHA-256 over the files sorted by path, each as its UTF-8 path, a zero byte,
and the SHA-256 of its bytes (``.DS_Store``, ``Thumbs.db`` and version-control
folders left out).

Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

# The same rules as MCMS (mcms.design.checker.IDENTIFIER, mcms.plugins.requirements).
IDENTIFIER = re.compile(r"^[a-z0-9][a-z0-9-]*$")
VERSION = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
REPOSITORY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
DIGEST = re.compile(r"^[0-9a-f]{64}$")
CLAUSE = re.compile(r"^\s*(>=|<=|==|>|<)\s*(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\s*$")

MANIFEST = "manifest.json"
EXTRA_FILES = {"README.md", "README.txt", "LICENSE", "LICENSE.md", "LICENSE.txt", "CHANGELOG.md"}
IGNORED_FILES = {".DS_Store", "Thumbs.db"}
IGNORED_VCS = {".git", ".hg", ".svn"}
MAX_ARCHIVE = 20 * 1024 * 1024
RELEASE_KEYS = {
    "version",
    "repository",
    "commit",
    "path",
    "sha256",
    "requires_mcms",
    "plugins",
    "reviewed_by",
    "reviewed_on",
}
PLUGIN = re.compile(r"^[a-z][a-z0-9_]*$")
THEME_KEYS = {"identifier", "name", "description", "author", "homepage", "releases"}


class Problem(Exception):
    """Something in the index or a release is wrong."""


# --- Files and the digest (keep identical to mcms.themestore.package) -------------------------


def _ignored(parts: tuple[str, ...]) -> bool:
    return parts[0] == "__MACOSX" or parts[-1] in IGNORED_FILES or any(p in IGNORED_VCS for p in parts)


def folder_files(folder: Path) -> dict[str, bytes]:
    """Return a folder's files by relative path (links refused, clutter left out)."""
    files: dict[str, bytes] = {}
    for path in sorted(folder.rglob("*")):
        parts = path.relative_to(folder).parts
        if _ignored(parts):
            continue
        if path.is_symlink():
            raise Problem(f"links are not allowed: {'/'.join(parts)}")
        if path.is_file():
            files["/".join(parts)] = path.read_bytes()
    return files


def zip_files(data: bytes, subdirectory: str = "") -> dict[str, bytes]:
    """Return the files of a GitHub archive's folder ``subdirectory``."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise Problem("the download is not a ZIP archive") from error
    entries: dict[str, zipfile.ZipInfo] = {}
    for entry in archive.infolist():
        name = entry.filename
        parts = tuple(name.rstrip("/").split("/"))
        if PurePosixPath(name).is_absolute() or any(p in ("", ".", "..") for p in parts):
            raise Problem(f"unsafe path in the archive: {name}")
        if not entry.is_dir() and not _ignored(parts):
            entries["/".join(parts)] = entry
    tops = {name.split("/", 1)[0] for name in entries}
    prefix = f"{tops.pop()}/" if len(tops) == 1 and all("/" in n for n in entries) else ""
    sub = "/".join(p for p in subdirectory.strip("/").split("/") if p)
    if sub:
        prefix += sub + "/"
    files = {name[len(prefix) :]: archive.read(entry) for name, entry in entries.items() if name.startswith(prefix)}
    if not files:
        raise Problem(f"the archive has no folder '{sub}'")
    return files


def digest(files: dict[str, bytes]) -> str:
    """Return the digest of a package's files (as MCMS computes it)."""
    total = hashlib.sha256()
    for relative in sorted(files):
        total.update(relative.encode("utf-8") + b"\x00")
        total.update(hashlib.sha256(files[relative]).digest())
    return total.hexdigest()


def listed_files(manifest: dict[str, Any]) -> set[str]:
    """The files a theme package's manifest lists."""
    listed = {MANIFEST}
    if isinstance(manifest.get("theme"), str):
        listed.add(manifest["theme"])
    for key in ("layouts", "pages", "sections", "templates"):
        for item in manifest.get(key) or []:
            if isinstance(item, dict) and isinstance(item.get("file"), str):
                listed.add(item["file"])
    return listed


def check_files(files: dict[str, bytes]) -> dict[str, Any]:
    """Check a package's files against its manifest; return the manifest."""
    if MANIFEST not in files:
        hint = sorted({n.split("/")[0] for n in files if n.endswith("/" + MANIFEST)})
        more = f" (is the package in {', '.join(hint)}? set the release's path)" if hint else ""
        raise Problem(f"no {MANIFEST} in the package folder{more}")
    try:
        manifest = json.loads(files[MANIFEST].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise Problem(f"{MANIFEST} is not valid JSON: {error}") from error
    if not isinstance(manifest, dict) or manifest.get("mcms_theme_package") != 1:
        raise Problem(f'{MANIFEST} is not a theme package ("mcms_theme_package": 1)')
    listed = listed_files(manifest)
    for relative in files:
        if relative not in listed and relative not in EXTRA_FILES:
            raise Problem(f"'{relative}' is not listed in {MANIFEST}")
    for relative in sorted(listed):
        if relative not in files:
            raise Problem(f"listed file missing: {relative}")
    return manifest


# --- The index -------------------------------------------------------------------------------


def valid_requirement(text: str) -> bool:
    """Whether ``text`` is an MCMS requirement such as '>=0.4.0' or '>=0.4.0,<1.0.0'."""
    return len(text) <= 100 and (not text.strip() or all(CLAUSE.fullmatch(p) for p in text.split(",")))


def check_structure(index: Any) -> list[tuple[str, dict[str, Any]]]:
    """Check the index's structure; return (identifier, release) pairs."""
    if not isinstance(index, dict) or index.get("format") != 1:
        raise Problem('index.json must be an object with "format": 1')
    if set(index) - {"format", "themes"}:
        raise Problem(f"unknown keys in index.json: {', '.join(sorted(set(index) - {'format', 'themes'}))}")
    themes = index.get("themes")
    if not isinstance(themes, list):
        raise Problem('index.json must have a "themes" list')
    releases = []
    identifiers: set[str] = set()
    for position, theme in enumerate(themes):
        where = f"themes[{position}]"
        if not isinstance(theme, dict):
            raise Problem(f"{where} must be an object")
        if set(theme) - THEME_KEYS:
            raise Problem(f"{where} has unknown keys: {', '.join(sorted(set(theme) - THEME_KEYS))}")
        for key in ("identifier", "name", "description", "author"):
            if not isinstance(theme.get(key), str) or not theme[key].strip():
                raise Problem(f"{where}.{key} must be a non-empty string")
        identifier = theme["identifier"]
        if not IDENTIFIER.fullmatch(identifier):
            raise Problem(f"{where}.identifier must be lowercase letters, digits and hyphens")
        if identifier in identifiers:
            raise Problem(f"'{identifier}' is listed twice")
        identifiers.add(identifier)
        if theme.get("homepage") and not str(theme["homepage"]).startswith("https://"):
            raise Problem(f"{where}.homepage must be https")
        if not isinstance(theme.get("releases"), list) or not theme["releases"]:
            raise Problem(f"{where}.releases must be a non-empty list")
        versions: set[str] = set()
        for number, release in enumerate(theme["releases"]):
            spot = f"{where}.releases[{number}]"
            if not isinstance(release, dict):
                raise Problem(f"{spot} must be an object")
            if set(release) - RELEASE_KEYS:
                raise Problem(f"{spot} has unknown keys: {', '.join(sorted(set(release) - RELEASE_KEYS))}")
            for key, pattern in {
                "version": VERSION,
                "repository": REPOSITORY,
                "commit": COMMIT,
                "sha256": DIGEST,
            }.items():
                if not isinstance(release.get(key), str) or not pattern.fullmatch(release[key]):
                    raise Problem(f"{spot}.{key} is missing or not valid")
            if release["version"] in versions:
                raise Problem(f"{spot}: version {release['version']} is listed twice")
            versions.add(release["version"])
            plugins = release.get("plugins", [])
            if not isinstance(plugins, list) or not all(isinstance(p, str) and PLUGIN.fullmatch(p) for p in plugins):
                raise Problem(f"{spot}.plugins must be a list of plugin identifiers")
            if not isinstance(release.get("requires_mcms", ""), str) or not valid_requirement(
                release.get("requires_mcms", "")
            ):
                raise Problem(f"{spot}.requires_mcms must be comparisons such as '>=0.4.0'")
            path = str(release.get("path", "")).strip("/")
            if path and any(part in ("", ".", "..") for part in path.split("/")):
                raise Problem(f"{spot}.path must be a folder inside the repository")
            releases.append((identifier, release))
    return releases


# --- Releases --------------------------------------------------------------------------------


def archive_url(release: dict[str, Any]) -> str:
    return f"https://codeload.github.com/{release['repository']}/zip/{release['commit']}"


def download(url: str) -> bytes:
    """Download an HTTPS URL (size-limited)."""
    request = urllib.request.Request(url, headers={"User-Agent": "mcms-theme-store check"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body: bytes = response.read(MAX_ARCHIVE + 1)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise Problem(
                f"could not download {url}: GitHub has no such commit in a public "
                "repository. Check that the repository is public, that its name is "
                "right, and that the commit is pushed (git branch -r --contains <commit>)."
            ) from error
        raise Problem(f"could not download {url}: {error}") from error
    except urllib.error.URLError as error:
        raise Problem(f"could not download {url}: {error}") from error
    if len(body) > MAX_ARCHIVE:
        raise Problem(f"{url} is larger than 20 MiB")
    return body


def release_files(release: dict[str, Any]) -> dict[str, bytes]:
    """Download a release's commit; return the package folder's files."""
    return zip_files(download(archive_url(release)), str(release.get("path", "")))


def check_release(identifier: str, release: dict[str, Any], files: dict[str, bytes] | None = None) -> None:
    """Check a release's files (downloaded unless given)."""
    files = release_files(release) if files is None else files
    manifest = check_files(files)
    if manifest.get("identifier") != identifier or manifest.get("version") != release["version"]:
        raise Problem(
            f"{MANIFEST} says {manifest.get('identifier')} {manifest.get('version')}, "
            f"the index says {identifier} {release['version']}"
        )
    if str(manifest.get("requires_mcms", "")).strip() != str(release.get("requires_mcms", "")).strip():
        raise Problem(
            f"{MANIFEST} requires MCMS {manifest.get('requires_mcms', '')!r}, "
            f"the index says {release.get('requires_mcms', '')!r}"
        )
    needed = [str(item.get("identifier")) for item in manifest.get("plugins") or [] if isinstance(item, dict)]
    if "plugins" in release and sorted(release["plugins"]) != sorted(needed):
        raise Problem(f"{MANIFEST} needs the plugins {needed}, the index says {release['plugins']}")
    found = digest(files)
    if found != release["sha256"]:
        raise Problem(f"digest is {found}, the index says {release['sha256']}")


def load_index(path: str) -> list[tuple[str, dict[str, Any]]]:
    return check_structure(json.loads(Path(path).read_text("utf-8")))


def main(argv: list[str] | None = None) -> int:
    """Run the checks; return the exit status."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--offline", action="store_true", help="Do not download releases.")
    parser.add_argument("--digest", metavar="DIR", help="Print the digest of a theme package folder.")
    parser.add_argument("--index", default=str(ROOT / "index.json"))
    options = parser.parse_args(argv)

    if options.digest:
        try:
            files = folder_files(Path(options.digest))
            check_files(files)
        except Problem as problem:
            print(f"error: {problem}", file=sys.stderr)
            return 1
        print(digest(files))
        return 0

    try:
        releases = load_index(options.index)
    except (Problem, json.JSONDecodeError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 1
    print(f"index.json: {len(releases)} release(s), structure OK")
    if options.offline:
        return 0

    failures = 0
    for identifier, release in releases:
        try:
            check_release(identifier, release)
        except Problem as problem:
            failures += 1
            print(f"error: {identifier} {release['version']}: {problem}", file=sys.stderr)
        else:
            print(f"{identifier} {release['version']}: OK")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
