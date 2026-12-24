set -euo pipefail
artifact="${ARTIFACT_DIR:-/tmp/artifact}"
ls -l "$artifact"
# متغير ناقص مايتفشّرش بعدين في الـsplit برسالة unbound variable مش
# مفهومة: بيتسأل هنا، وباسمه، وقبل ما أي حاجة تتنشر.
base="${INSTALLER_NAME:-}"
legacy="${INSTALLER_LEGACY_NAME:-}"
if [ -z "$base" ] || [ -z "$legacy" ]; then
  echo "INSTALLER_NAME and INSTALLER_LEGACY_NAME must both be exported by the step above: got '$base' and '$legacy'. The pair this release would publish is not the pair that was checked. Refusing to publish."
  exit 1
fi
# الاسمين بيتنشروا، مش الجديد بس. الفحص فوق بيتأكد إن الاتنين موجودين
# ومتطابقين، وبعد كده كان واحد بس اللي بيتنشر - يعني وعد إن نسخة
# متسطّبة قبل التغيير تلاقي تحديث كان بيتنفّذ بخطوة يدوية محدش كتبها.
# التحديث اللي مش لاقي ملف يعرفه ما بيقولش حاجة وما بيحاولش تاني.
echo "publishing $base and $legacy"
for name in "$base" "$legacy"; do
  if [ ! -f "$artifact/$name" ]; then
    echo "no $name in the artifact at publish time: both names were checked above, so the artifact changed under the step. Refusing to publish."
    exit 1
  fi
done
( cd "$artifact" \
    && sha256sum "$base" "$legacy" > setup.sha256 \
    && cat setup.sha256 \
    && split -b 90M -d "$base" part_new_ \
    && split -b 90M -d "$legacy" part_legacy_ )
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
