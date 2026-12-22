# MCMS theme store

The list of reviewed themes that [django-mcms](https://github.com/7th-Pixel-Studio/django-mcms)
sites (0.4.0 and later) can install from **MCMS Theme store › Store themes › Theme store**
in the admin, or with `manage.py mcms_theme install-store <identifier>`.

A theme in the store is a **theme package**: the theme, a **starter** of
layouts, pages and shared sections that a site can load to begin with,
**templates** the editor offers on sites using the theme, and the list of
**plugins** it needs (installed with the theme, from the
[plugin store](https://github.com/7th-Pixel-Studio/mcms-plugin-store), once
a superuser agrees). See
[Themes › The theme store](https://github.com/7th-Pixel-Studio/django-mcms/blob/main/docs/Guides/03-Themes.md)
and the [package format](https://github.com/7th-Pixel-Studio/django-mcms/blob/main/docs/Packages/themestore.md).

## How it works

MCMS reads [`index.json`](index.json) from this repository's `main` branch
(`MCMS_THEME_STORE_URL`). Each release pins a package's repository, the
**exact commit** that was reviewed, the package's folder in it, the MCMS
versions it works with, and the **digest** of its files:

```json
{
  "format": 1,
  "themes": [
    {
      "identifier": "harbour",
      "name": "Harbour",
      "description": "Calm blues and plenty of space.",
      "author": "Someone",
      "homepage": "https://github.com/someone/mcms-themes/tree/main/harbour",
      "releases": [
        {
          "version": "1.0.0",
          "repository": "someone/mcms-themes",
          "commit": "0123456789abcdef0123456789abcdef01234567",
          "path": "harbour",
          "requires_mcms": ">=0.4.0",
          "plugins": ["gallery"],
          "sha256": "…64 hex digits…",
          "reviewed_by": "reviewer-login",
          "reviewed_on": "2026-12-22"
        }
      ]
    }
  ]
}
```

MCMS downloads `https://codeload.github.com/<repository>/zip/<commit>`, runs
its package checks, and installs the theme only if its identifier, version
and digest match. A change to the theme's repository after the review
therefore cannot reach any site. Each new version installs **beside** the
ones a site already has; the site switches when it is ready.

## Previews

The [Publish the previews](.github/workflows/previews.yml) workflow installs
every release in a fresh MCMS, loads its starter, renders the pages and takes
screenshots. The result is published on GitHub Pages at
<https://7th-pixel-studio.github.io/mcms-theme-store/>, where MCMS reads
`previews/<identifier>/<version>/` (`index.html`, a page per starter page,
`desktop.png`, `phone.png`) to show a theme before it is installed.

## Listing a theme

1. Put the package in a public GitHub repository (at the top, or in a folder).
   `manage.py mcms_theme export-package <theme> --output <folder> …` writes one
   from a theme and pages on your site.
2. Check it, and get its digest, at the commit you want listed:

   ```bash
   python manage.py mcms_theme check-package path/to/package
   # or, here (MCMS installed):
   python scripts/check_packages.py --package path/to/package
   # or, standard library only (no content checks):
   python scripts/check_index.py --digest path/to/package
   ```
3. Open a pull request adding the theme (or a new release) to `index.json`.
   CI checks the structure, downloads the commit, runs MCMS's checks and
   builds the previews (the **previews** artifact of the run).
4. A member of the 7th Pixel Studio organisation reviews the package
   ([REVIEWING.md](REVIEWING.md)) and approves. Only then is it merged.

Releases are never edited: a new version is a new release, reviewed again.

A theme's plugins must be listed in the plugin store (or ship with MCMS)
before the theme is listed here, or neither sites nor the previews can
install them.

## Repository settings (for the organisation)

- Protect `main`: pull requests only, CI must pass, **review from Code Owners
  required**, no force pushes.
- Create the team `theme-reviewers` (see [CODEOWNERS](.github/CODEOWNERS)).
- **Settings › Pages › Source: GitHub Actions**, for the previews.
- The workflows install `django-mcms>=0.4.0` from PyPI. To use another
  MCMS (a tag, before it is on PyPI), set the repository variable
  `MCMS_REQUIREMENT`, for example
  `git+https://github.com/7th-Pixel-Studio/django-mcms@v0.4.0`.

## Checking locally

```bash
python -m unittest discover -s tests
python scripts/check_index.py --offline   # structure only
python scripts/check_index.py             # also downloads every release

pip install "django-mcms>=0.4.0" playwright && python -m playwright install chromium
python scripts/check_packages.py          # MCMS's checks on every release
python scripts/build_previews.py --output _site
python scripts/screenshot_previews.py --output _site
python -m http.server -d _site            # then open http://localhost:8000
```

`build_previews.py --package DIR` builds the preview of a local package.

Licensed under the BSD 3-Clause licence ([LICENSE](LICENSE)).
