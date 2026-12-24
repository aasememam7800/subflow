set -euo pipefail
artifact="${ARTIFACT_DIR:-/tmp/artifact}"
tag="v${INSTALLER_VERSION}"
if [ -z "${INSTALLER_VERSION:-}" ]; then
  echo "INSTALLER_VERSION is empty: the step above did not pass the version it checked, so there is no tag to attach to. Refusing."
  exit 1
fi
if ! gh api "repos/$REPO/releases/tags/$tag" > /tmp/release.json 2>/tmp/release.err; then
  echo "no release for tag $tag: this workflow publishes the installer parts and the release assets, and it does not create the release itself. Create the release for $tag, then run this again. ($(cat /tmp/release.err))"
  exit 1
fi
# الإصدار لازم يكون اللي التحديث بيقراه. التحديث بيقرا releases/latest،
# وGitHub مش بيرجّع prerelease ولا draft منه: الإصدار اللي مش stable
# معناه إن كل نسخة متسطّبة بتسأل، تلاقي 404، وتسكت. وv4.0.0 نفسها
# مرفوعة prerelease، فده مش خطر نظري.
if [ "$(jq -r '.draft' /tmp/release.json)" = "true" ] || \
   [ "$(jq -r '.prerelease' /tmp/release.json)" = "true" ]; then
  echo "the release for $tag is a draft or a prerelease: releases/latest does not return it, so every installed copy's update check fails and says nothing. Refusing to attach installers to it."
  exit 1
fi
# الـtag هو مصدر النسخة عند التحديث (tag[1:])، وهو اللي بيتبني منه اسم
# الملف. tag زي v4.1.0-rc1 بيخلي كل نسخة تسأل وتفشل وتسكت.
release_tag=$(jq -r '.tag_name // ""' /tmp/release.json)
if [ "$release_tag" != "$tag" ]; then
  echo "the release's tag is '$release_tag' where this build is '$tag'. The updater takes the version from the tag, so a tag that is not v plus the version makes every installed copy check, fail and stay silent. Refusing."
  exit 1
fi
for name in "$INSTALLER_NAME" "$INSTALLER_LEGACY_NAME"; do
  if [ ! -f "$artifact/$name" ]; then
    echo "no $name in the artifact, so there is nothing to attach under that name. Refusing."
    exit 1
  fi
  gh release upload "$tag" "$artifact/$name" --clobber --repo "$REPO"
done
echo "attached $INSTALLER_NAME and $INSTALLER_LEGACY_NAME to $tag"
