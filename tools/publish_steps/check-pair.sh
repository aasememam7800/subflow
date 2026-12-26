set -euo pipefail
artifact="${ARTIFACT_DIR:-/tmp/artifact}"
env_file="${GITHUB_ENV:-/dev/null}"
version_file="$artifact/installer_version.txt"
if [ ! -f "$version_file" ]; then
  echo "no $(basename "$version_file") in the artifact: nothing in it says which version this build is, and reading that off the file names is how a stale pair gets published. Refusing to publish."
  exit 1
fi
version=$(tr -d '\r\n' < "$version_file")
if ! printf '%s' "$version" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'; then
  echo "$(basename "$version_file") does not hold a stable X.Y.Z version: $(cat "$version_file"). Refusing to publish."
  exit 1
fi
# النسخة اللي جوّا الـexe، اللي البناء قراها من الملف نفسه. الاسم بيتعمل من
# الرقم اللي في installer_version.txt، فلو الملف اللي في الـartifact مش
# البناء ده، الاسم هيفضل صح واللي جوّه غلط. السطرين دول هما اللي بيسألوا
# الملف عن نفسه بدل ما يثقوا في اسمه.
built_file="$artifact/built_exe_version.txt"
if [ ! -f "$built_file" ]; then
  echo "no $(basename "$built_file") in the artifact: nothing in it says which version the installer itself carries, and the file name is not evidence of what is inside it. Refusing to publish."
  exit 1
fi
built=$(tr -d '\r\n' < "$built_file")
if [ -z "$built" ]; then
  echo "$(basename "$built_file") is empty: the build read no FileVersion from the installer it produced. Refusing to publish."
  exit 1
fi
# صفر مش نسخة: 0.0.0.0 بيعدّي فحص الشكل (X.Y.Z) وبيتحسب 0.0.0، فكل
# إصدار بيترفض للأبد برسالة بتقول إن الملف مش البناء ده. الفحص هنا كمان،
# مش في البناء بس، لأن الـartifact ممكن ييجي من بناء قديم.
if printf '%s' "$built" | grep -Eq '^0+(\.0+){1,3}$'; then
  echo "$(basename "$built_file") says $built: a version resource written as zeros is the absence of a version, not one. Refusing to publish."
  exit 1
fi
# ويندوز بيرجّع أربع أجزاء (X.Y.Z.0) والإصدار هنا تلاتة: بنقارن التلاتة
# اللي رقم الإصدار بيدّعيها، وبنقول الرقم اللي اتقرا زي ما هو لو فشل.
built_short=$(printf '%s' "$built" | awk -F. '{print $1"."$2"."$3}')
if [ "$built_short" != "$version" ]; then
  echo "the installer carries version $built, which is not the version this build recorded ($version in $(basename "$version_file")). The artifact is not the build it is named after. Refusing to publish."
  exit 1
fi
echo "built_exe_version=$built"
new_name="Sardoon_Setup_v${version}.exe"
old_name="SubFlow4_Setup_v${version}.exe"
new="$artifact/$new_name"
old="$artifact/$old_name"
echo "publishing version $version"
missing=0
for path in "$new" "$old"; do
  if [ ! -f "$path" ]; then
    echo "no $(basename "$path") in the artifact: version $version is not there under that name, so this release could not reach either new or existing copies. Refusing to publish."
    missing=1
  fi
done
if [ "$missing" -ne 0 ]; then
  exit 1
fi
if ! cmp -s "$new" "$old"; then
  echo "the two installers for $version are not the same bytes: $new_name and $old_name. Refusing to publish."
  exit 1
fi
echo "same_bytes=true"
{
  echo "INSTALLER_PATH=$new"
  echo "INSTALLER_NAME=$new_name"
  echo "INSTALLER_LEGACY_PATH=$old"
  echo "INSTALLER_LEGACY_NAME=$old_name"
  echo "INSTALLER_VERSION=$version"
} >> "$env_file"
