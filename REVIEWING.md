# Reviewing a theme release

A release in `index.json` is a promise to every MCMS site that installs it:
this exact package was looked at and found safe and fit. MCMS installs a
store theme only when the downloaded files have the listed digest, so review
the files at the pinned commit, not the repository's current state.

Theme packages cannot run code: they are JSON (a theme, layouts, pages) that
MCMS checks on install. What a review guards against is content: misleading
or unsuitable text, links to places a site would not want, images that may
not be used, and pages that do not work.

## Before reading the package

1. The commit is a full 40-character SHA in a **public** repository.
2. CI passes: the structure is valid; the files at the commit have the listed
   identifier, version, `requires_mcms` and `sha256`; MCMS's own checks pass;
   the previews build.
3. The `path` points at the package's folder, which holds only
   `manifest.json`, the files it lists and README, LICENSE or CHANGELOG files.
4. The licence allows us to list it.

## Reading the package

Open the **previews** artifact of the pull request's check run (`index.html`)
and every starter page at both widths, then read the files.

- **Text** is sample text a site owner will replace: neutral, free of
  advertising, and with no real people's names, addresses or phone numbers
  (use `example.com` and numbers such as `+1 555 0100`).
- **Links** go to the starter's own pages, `#` anchors, `mailto:` with an
  `example.com` address, or well-known sites the theme needs to show. No
  shorteners, no tracking parameters.
- **Images** are embedded (`data:image/…`, small) or from Unsplash. Every
  Unsplash photo has a credit in `manifest.json` that names the real
  photographer and photo page, and the page shows the credit. Open each
  credit's links and check that they match the photo.
- **Plugins**: pages and templates may use the hooks of bundled plugins and
  of the plugins the manifest lists (MCMS checks that). Each listed plugin
  must be in the plugin store with a release that fits `requires`, and the
  release's `plugins` in `index.json` must match the manifest (CI checks
  that). Ask whether each one is really needed: every plugin is something
  more a site must install.
- **Shared sections and templates**: read them like pages. Sections are
  published when a starter loads, so they must make sense on their own;
  templates should be useful on any page, not copies of the sample pages.
- **Accessibility**: one `h1` per page, headings in order, readable contrast,
  link text that says where it goes, images with `alt` text.
- **Design**: the theme passes MCMS's theme checker (CI); look for layouts
  that break on a phone, unreadable text over images, and motion that does
  not respect reduced motion.

## Approving

- Approve only if you are a member of the 7th Pixel Studio organisation and
  have looked at every page and read every listed file.
- Optionally record yourself in the release (`reviewed_by`, `reviewed_on`).
- A new version is a new review: add a new release, never change an existing
  one's commit or `sha256`.

## Removing a release

If a listed release turns out to be unsuitable, remove it from `index.json`
at once and open an issue. Sites keep what they installed, so also announce it.
