# Windows updates and first-release checklist

By default the frozen Windows Qt app checks the public GitHub latest stable
release on startup and when the window is shown again, if its last definitive
check was at least 24 hours ago. It does not poll in the tray or interrupt an
already approved download or verified installer handoff. Settings can turn
automatic checks off. The app saves the check time, not the offer;
restarting inside the 24-hour window won't show a previous offer or request a
fresh one. Turning off checks does not cancel a download already accepted. The
app ignores older builds and won't download an installer without acceptance. This is an
update notification and a guided install, not automatic installation. The Tk
package manager's "Check for package updates" still checks Python packages only.

## Choice

| Option | Behavior and maintenance | Signing and hosting |
| --- | --- | --- |
| GitHub release JSON + current Inno installer (chosen) | Users see the version and actual asset size and choose whether to download. Keep the existing PyInstaller one-folder build, Inno AppId and install wizard. Every accepted update still uses the full installer. | Existing public GitHub Releases suffices; no signing certificate is needed by this code. SHA-256 checks bytes against GitHub's metadata, not independent publisher identity. |
| Inno Setup alone | Reuses the installer and Windows file-lock checks, but does not give the running app a version check or offer. Use it after download, not in place of the feed. | No additional hosting. Authenticode is separate from Inno's locking/install behavior. |
| WinSparkle | A framework for the existing installer, appcast and update UI. Adds a native DLL, appcast publishing and signing-key handling, and still downloads the full installer in this design. | Static HTTPS appcast can be hosted free. WinSparkle uses EdDSA update signing, separate from Windows Authenticode. |
| Squirrel.Windows | Full and delta packages via NuGet and a RELEASES index; requires adopting its packaging and lifecycle rather than leaving the Inno install unchanged. | Static hosting is possible, including GitHub Releases. Authenticode is recommended for Windows trust and distinct from packaging. |
| Differential patch with existing Inno | Possible without paid hosting, but not ready. A patch against a solid LZMA2 installer may perform poorly. Start by measuring successive real builds; file-level changes in the PyInstaller tree can avoid resending unchanged large dependencies. Needs exact base identification, patch/full verification, staging, Windows upgrade/failure testing and a full fallback. | Version-paired artifacts can live on Releases. Require a verified signed result before relying on publisher identity; no separate hosting charge is implied. |

Start with the full verified installer. Resumable downloads could save data on a
retry but not on each release; neither resume nor deltas are implemented. Compare
real consecutive builds before committing to a patch format. Moving some heavy
bundled dependencies to optional downloads is a separate first-run/offline tradeoff.

Sources: [GitHub latest-release API](https://docs.github.com/en/rest/releases/releases),
[asset response](https://docs.github.com/en/rest/releases/assets),
[release limits](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases),
[Inno AppMutex](https://jrsoftware.org/inno-setup/documentation/topic_setup_appmutex.htm),
[Restart Manager](https://jrsoftware.org/inno-setup/documentation/topic_setup_closeapplications.htm),
[Inno restart control](https://jrsoftware.org/inno-setup/documentation/topic_setup_restartapplications.htm),
[WinSparkle setup](https://winsparkle.org/guides/getting-started/),
[Squirrel packaging](https://github.com/Squirrel/Squirrel.Windows/blob/master/docs/getting-started/2-packaging.md),
[Squirrel deltas](https://github.com/Squirrel/Squirrel.Windows/blob/develop/docs/using/delta-packages.md),
[Windows SmartScreen](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation).

## Release contract and go/no-go

1. Decide the product version and signing policy before building release bytes.
   Current installer version comes from `video_clean.py` (`APP_VERSION`, also
   mirrored in `bootstrap.py` and used by the README check). `UI_VERSION` is a
   separate label today; it is not used for update comparison. Pick a stable
   `X.Y.Z`; make the GitHub tag `vX.Y.Z` and attach the x64 installer under both
   names the build produces, `Mihbar4_Setup_vX.Y.Z.exe` and
   `SubFlow4_Setup_vX.Y.Z.exe`, from one build's artifact. No parts or optional
   tools match the feed.

   **The rename transition.** The installer carries the product name now. A copy
   installed from a build before the rename runs an updater that only knows
   `SubFlow4_Setup_vX.Y.Z.exe`, so a release published under the new name alone
   would leave every existing installation unable to find anything to install,
   with no error the person could act on. So the build produces both names from
   one installer: `Mihbar4_Setup_vX.Y.Z.exe` and `SubFlow4_Setup_vX.Y.Z.exe`.
   That is the `Produce the pre-rename installer name as well` step in
   `build-windows.yml`: it copies the built installer, hashes both files, and
   fails the build if the sizes or the SHA-256 values differ. The uploaded
   artifact carries both, and `publish-installer.yml` refuses an artifact whose
   two names are not the same bytes. `subflow_update.parse_release` prefers the
   new name and falls back to the old one, so new copies download the new name
   and old copies still update.

   What that proves, and what it does not. The two files a release attaches are
   the same bytes as they leave CI, so a release assembled from one build's
   artifact is safe for old and new copies alike. The client does not compare the
   two names against each other: it verifies the file it downloaded against that
   asset's own digest in the release JSON, which proves the bytes are the ones
   GitHub recorded for that asset, not that both assets came from the same build.
   A release assembled by hand from two different builds would pass the client's
   check and still be wrong, which is why both files are attached from a single
   artifact.

   Once the installed base has moved, a later release drops the old name, and
   `LEGACY_ASSET_NAMES` can be emptied with it. A copy that skips the transition
   release and only then asks for an update finds no asset it recognises; it
   needs one manual install to get the current updater.
2. Build the approved revision with the Windows workflow. Get the complete
   installer from that exact successful run's setup artifact, not a `builds`
   branch or an older CI artifact. `Publish installer parts` targets a Git
   branch, not GitHub Releases, and is not part of this checklist. As checked
   December 17, 2026, it has pushed successfully before (see
   [the successful push step](https://github.com/aasememam7800/subflow/actions/runs/49971009199/job/154028980900)),
   but no `builds` ref or public release was visible at the check.
3. On clean Windows, test install and in-place upgrade from known prior builds,
   including a frozen app with unsaved work, Setup started while a copy is open,
   user declining/canceling, an unsigned or newly signed file as applicable,
   portable installations if supported, and preserving settings/projects. Check
   the PyInstaller Qt TLS backend, live GitHub CDN redirect, and NTFS download
   mark across the final rename. Local tests don't exercise Windows or real Setup.
4. For review, show the exact tag, commit, file name, byte length, SHA-256,
   signature status (Authenticode verification result), and release notes.
   Do not create or publish a release or tag until authorized. If unsigned,
   say Windows may warn about an unrecognized publisher or block execution under
   its settings. Signing identifies the publisher, not a promise of no warning.
5. After authorization, attach the final installer to a stable GitHub Release
   marked Latest. The GitHub API must report `uploaded`, the exact installer
   name and byte size, and `digest: sha256:...` matching the locally recorded
   bytes. Enable immutable releases where appropriate; do not replace a published
   installer in place. Verify the public release and the updater end to end with
   an older approved test build. Clients without the updater need a one-time
   manual install to acquire it.

The installer is saved under the current user's SubFlow app data in an isolated
folder. A byte count and digest must both match before a Windows download mark
is added and the file is exposed as an EXE. "Show installer" opens the folder,
not the installer. The user saves work, exits SubFlow and starts Setup. The Qt
process mutex protects updater-equipped copies; older versions rely on the
visible Windows Restart Manager prompt and the instruction to close the app.
The startup check doesn't offer older builds. It cannot stop a person from
manually finding and running an unrelated or previously saved installer.
