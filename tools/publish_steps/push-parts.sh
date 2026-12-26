set -euo pipefail
artifact="${ARTIFACT_DIR:-/tmp/artifact}"
ls -l "$artifact"
# متغير ناقص مايتفشّرش بعدين في الـsplit برسالة unbound variable مش
# مفهومة: بيتسأل هنا، وباسمه، وقبل ما أي حاجة تتنشر.
base="${INSTALLER_NAME:-}"
if [ -z "$base" ]; then
  echo "INSTALLER_NAME must be exported by the step above: got '$base'. The installer this release would publish is not the one that was checked. Refusing to publish."
  exit 1
fi
echo "publishing $base"
for name in "$base"; do
  if [ ! -f "$artifact/$name" ]; then
    echo "no $name in the artifact at publish time: it was checked above, so the artifact changed under the step. Refusing to publish."
    exit 1
  fi
done
( cd "$artifact" \
    && sha256sum "$base" > setup.sha256 \
    && cat setup.sha256 \
    && split -b 90M -d "$base" part_new_ )
git config user.name "subflow-ci"
git config user.email "ci@users.noreply.github.com"
git checkout --orphan builds
git rm -rf --cached . >/dev/null 2>&1 || true
find . -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
mkdir -p builds
cp "$artifact"/part_* "$artifact"/setup.sha256 builds/
ls -l builds
git add -A builds
git commit -q -m "Installer parts for run $RUN_ID"
git push --force origin builds
