## Theme

- Identifier and version:
- Repository and commit (full 40-character SHA):
- Folder in the repository (`path`, empty for the top):
- `requires_mcms` (as in `manifest.json`):
- `plugins` (as in `manifest.json`; each must be in the plugin store):
- `sha256` (from `python scripts/check_index.py --digest <theme folder>`, `python scripts/check_packages.py --package <theme folder>` or `manage.py mcms_theme check-package`):

## Author checklist

- [ ] The commit is pushed to a public repository and will not be deleted.
- [ ] `manifest.json` has the identifier, version and `requires_mcms` above.
- [ ] `manage.py mcms_theme check-package` passes on the current MCMS.
- [ ] The starter loads into a site and every page looks right on a phone and a desktop.
- [ ] Every photo is from Unsplash and credited in `manifest.json` (or is a small embedded image I made).
- [ ] The licence allows 7th Pixel Studio to list it.

Reviewers: follow [REVIEWING.md](../REVIEWING.md), and look at the previews (the **previews** artifact of this pull request's check). Only members of the 7th Pixel Studio organisation may approve.
