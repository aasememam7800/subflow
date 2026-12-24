set -euo pipefail
artifact="${ARTIFACT_DIR:-/tmp/artifact}"
tag="v${INSTALLER_VERSION}"
gh api "repos/$REPO/releases/tags/$tag" > /tmp/release.json
# الشروط اللي التحديث بيقراها، متقراه هنا كمان: مش draft، مش
# prerelease، والـtag بالظبط v + النسخة. من غيرهم الإصدار موجود ومفيش
# نسخة متسطّبة تقدر توصله.
if [ "$(jq -r '.draft' /tmp/release.json)" = "true" ]; then
  echo "the release for $tag is still a draft: nothing installed can see it. Refusing."
  exit 1
fi
if [ "$(jq -r '.prerelease' /tmp/release.json)" = "true" ]; then
  echo "the release for $tag is a prerelease: releases/latest never returns it, so every installed copy's update check fails and stays silent. Refusing."
  exit 1
fi
if [ "$(jq -r '.tag_name // ""' /tmp/release.json)" != "$tag" ]; then
  echo "the release's tag is not '$tag': the updater builds both the version and the asset name from it. Refusing."
  exit 1
fi
# سؤال العميل نفسه، مش بديلنا عنه: التحديث بيقرا releases/latest، فلازم
# اللي بيرجعه يكون الإصدار ده. الشرط ده بيمسك الـprerelease والـdraft
# والحالة اللي إصدارنا مش هو اللي العميل هيختاره، في فحص واحد. اللي
# مايمسكوش: hotfix لنسخة أقدم ينشر بعدنا - ده عيب في اختيار العميل
# للـfeed وبيتصلح في فرعه، مش هنا.
if ! gh api "repos/$REPO/releases/latest" > /tmp/latest.json 2>/tmp/latest.err; then
  echo "releases/latest returns nothing for this repository, and that is the endpoint every installed copy reads: no client can see $tag. Refusing. ($(cat /tmp/latest.err))"
  exit 1
fi
latest_tag=$(jq -r '.tag_name // ""' /tmp/latest.json)
if [ "$latest_tag" != "$tag" ]; then
  echo "releases/latest is '$latest_tag' where this build is '$tag': a client reading that endpoint would not pick this release. Refusing."
  exit 1
fi
# الأسماء اللي شكلها مثبّت لازم تكون الاتنين بالظبط. ملف تالت بنفس
# الشكل معناه إن اللي اترفع مش اللي اتبنى.
mapfile -t on_release < <(jq -r '.assets[]?.name
  | select(test("_Setup_v[0-9]+\\.[0-9]+\\.[0-9]+\\.exe$"))' /tmp/release.json | sort)
mapfile -t wanted < <(printf '%s\n' "$INSTALLER_NAME" "$INSTALLER_LEGACY_NAME" | sort)
if [ "${on_release[*]:-}" != "${wanted[*]:-}" ]; then
  echo "the release for $tag carries [${on_release[*]:-nothing}] where this build made [${wanted[*]}]. Refusing: the release is not the pair that was built."
  exit 1
fi
for name in "$INSTALLER_NAME" "$INSTALLER_LEGACY_NAME"; do
  want_size=$(stat -c %s "$artifact/$name")
  want_hash=$(awk -v n="$name" '$2 == n {print $1}' "$artifact/setup.sha256")
  if [ -z "$want_hash" ]; then
    echo "$(basename setup.sha256) in the artifact does not cover $name, so there is nothing to compare the release against. Refusing."
    exit 1
  fi
  info=$(jq -c --arg n "$name" '.assets[] | select(.name == $n)' /tmp/release.json)
  got_size=$(printf '%s' "$info" | jq -r '.size')
  if [ "$got_size" != "$want_size" ]; then
    echo "$name on the release is $got_size bytes, this build made $want_size. The asset is not the file this run built. Refusing."
    exit 1
  fi
  # نفس الحاجات اللي التحديث بيتحقق منها قبل ما ينزّل بايت واحد
  # (subflow_update.py:144-150): الحالة uploaded، والرابط بالظبط اللي
  # التحديث بيبنيه بنفسه ويقارن بيه، وبصمة sha256 موجودة ومطابقة
  # للـchecksum بتاعنا. الحجم لوحده مش دليل، وملف بحالة تانية أو
  # برابط تاني معناه كل النسخ المتسطّبة بتفشل وهي ساكتة وإحنا خضرا.
  got_state=$(printf '%s' "$info" | jq -r '.state // ""')
  if [ "$got_state" != "uploaded" ]; then
    echo "$name on the release is in state '$got_state', not 'uploaded': an installed copy refuses metadata in any other state. Refusing."
    exit 1
  fi
  want_url="https://github.com/$REPO/releases/download/$tag/$name"
  got_url=$(printf '%s' "$info" | jq -r '.browser_download_url // ""')
  if [ "$got_url" != "$want_url" ]; then
    echo "$name on the release points at '$got_url' where the updater builds '$want_url' itself and compares. An asset attached another way has no matching entry. Refusing."
    exit 1
  fi
  got_digest=$(printf '%s' "$info" | jq -r '.digest // ""')
  if [ -z "$got_digest" ]; then
    echo "$name on the release has no digest: the updater requires sha256:<64 hex> and refuses the asset without it. Refusing."
    exit 1
  fi
  if [ "$got_digest" != "sha256:$want_hash" ]; then
    echo "$name on the release has digest $got_digest, this build's own checksum is sha256:$want_hash. The asset is not the bytes this run built. Refusing."
    exit 1
  fi
done
# القاعدة نفسها اللي الاختبارات بتمتحنها، بتتنادى هنا كمان: قبل كده كانت
# version_stamp.release_problems متغطية بالاختبارات وبلا نداء في الإنتاج،
# فاللي كان بيشتغل وقت النشر هو الـshell، واللي كان بيتختبر هو الموديول.
python3 tools/version_stamp.py --check-release \
  --release /tmp/release.json --latest /tmp/latest.json \
  --version "$INSTALLER_VERSION" \
  --name "$INSTALLER_NAME" --name "$INSTALLER_LEGACY_NAME" \
  --hashes "$artifact/setup.sha256"
echo "the release for $tag carries $INSTALLER_NAME and $INSTALLER_LEGACY_NAME, at the sizes and hashes this build recorded"
