# Building and releasing SubFlow

This file is the contract between the build pipeline and the in-app updater
(`updates.py`). If a release does not follow it, the app will not see the update.

## What a release must contain

1. **A tag that is a version number**: `v3.4.37` or `3.4.37`. The app compares the tag
   with its own `APP_VERSION` (`video_clean.py`) number by number, so `3.4.10` is newer
   than `3.4.9` and `v` prefixes do not matter. Do not use dates or names as tags.
2. **The installer asset, named exactly** `SubFlow-<version>-setup.exe`
   (for example `SubFlow-3.4.37-setup.exe`). The updater only looks at assets whose name
   matches `^SubFlow-(\d+(\.\d+)*)-setup\.exe$`; anything else is ignored and the user is
   told the release has no installer.
3. **A checksum for that file**, one of:
   - GitHub's own asset digest (the `digest` field the API returns, `sha256:...`), which
     is filled automatically on upload, or
   - a sidecar asset named `SubFlow-<version>-setup.exe.sha256` containing the hex digest
     (the usual `sha256sum` output line is fine; the app reads the first 64 hex characters).

   Without a checksum the app refuses to run the installer. That is deliberate: an update
   that cannot be verified is not installed.
4. **Release notes** in the release body, and the release must be **published**, not a
   draft. Drafts are skipped.

## Visibility

The updater calls the public GitHub API without a token:

    GET https://api.github.com/repos/aasememam7800/subflow/releases?per_page=10

That works only if the repository (or at least its releases) is visible to anonymous
callers. **`aasememam7800/subflow` is currently private**, so an unauthenticated call
returns 404 and the app will report "No releases yet". Before shipping an updater to
customers, one of these has to happen:

- make the repository public (releases only can stay useful to the updater even if the
  code is public too), or
- publish releases from a public repository and point `updates.RELEASES_URL` at it, or
- serve a small public JSON feed with the same shape and point the URL there.

Shipping a GitHub token inside the app is not an option: it would be extractable and it
would grant more than reading releases.

Anonymous GitHub API calls are limited to 60 per hour per IP. The app treats a 403/429 as
"GitHub is limiting checks right now" and never retries in a loop.

## Build steps

1. `python check_release.py` — must end with `READY`. It checks the version, the language
   tables, the pinned ffmpeg and model downloads, and rule 15: no runtime package updates,
   the updater asset pattern matching the current `APP_VERSION`, and this file existing.
2. `python -m unittest discover -s tests` for the suites that can run on the build machine.
3. Build the installer with Inno Setup (`installer_qt.iss`), producing
   `SubFlow-<version>-setup.exe`.
4. Compute the checksum: `sha256sum SubFlow-<version>-setup.exe > SubFlow-<version>-setup.exe.sha256`
   (or rely on GitHub's asset digest).
5. Create the GitHub release with the tag from step 1, upload the installer and the
   `.sha256` file, paste the notes, publish.

## What the app does with it

- **Manual check**: Tools → Packages → "Check for updates". Shows the version and the size.
- **Install**: "Install the update" downloads the installer into the app data folder,
  verifies the sha256 (a mismatch deletes the file and shows a plain message), and then
  starts the installer. Nothing is installed silently.
- **Automatic check**: off by default. When the user turns on "Check for updates on
  startup", the app checks once, a few seconds after launch, and only shows a line in the
  status bar if a newer version exists. It never downloads anything by itself.
