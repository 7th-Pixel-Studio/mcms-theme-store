#!/usr/bin/env python3
"""
Check theme packages with MCMS itself: the same checks a site runs on install.

Usage::

    pip install "django-mcms>=0.4.0"
    python scripts/check_packages.py                 # every release in index.json
    python scripts/check_packages.py --package DIR   # one package folder (authors)

For each release the pinned commit is downloaded and read with
``mcms.themestore.package.read_zip``, then ``check_package`` checks the theme,
the layouts, the pages, the images and the credits. The package's identifier,
version, ``requires_mcms`` and digest must equal the release's.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from check_index import ROOT, Problem, archive_url, download, load_index
from mcms_setup import setup


def describe(package: object) -> str:
    pages = len(getattr(package, "pages", ()))
    layouts = len(getattr(package, "layouts", ()))
    credits = len(getattr(package, "credits", ()))
    return f"{pages} page(s), {layouts} layout(s), {credits} photo credit(s)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--package", metavar="DIR", help="Check one package folder instead.")
    parser.add_argument("--index", default=str(ROOT / "index.json"))
    options = parser.parse_args(argv)
    setup()
    from mcms.themestore.exceptions import ThemeStoreError
    from mcms.themestore.package import check_package, read_folder, read_zip

    if options.package:
        try:
            package = check_package(read_folder(Path(options.package)))
        except ThemeStoreError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"{package.identifier} {package.version}: OK, {describe(package)}")
        print(f"sha256: {package.digest}")
        return 0

    try:
        releases = load_index(options.index)
    except Problem as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 1
    failures = 0
    for identifier, release in releases:
        name = f"{identifier} {release['version']}"
        try:
            package = check_package(read_zip(download(archive_url(release)), str(release.get("path", ""))))
            found = (package.identifier, package.version, package.requires_mcms.strip(), package.digest)
            wanted = (identifier, release["version"], str(release.get("requires_mcms", "")).strip(), release["sha256"])
            if found != wanted:
                raise Problem(f"the package is {found}, the index says {wanted}")
        except (Problem, ThemeStoreError) as error:
            failures += 1
            print(f"error: {name}: {error}", file=sys.stderr)
        else:
            print(f"{name}: OK, {describe(package)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
