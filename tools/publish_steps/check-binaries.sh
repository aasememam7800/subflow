set -euo pipefail
# A run id can be named by hand, and a pull request's build is a run
# like any other. The automatic trigger above already refuses anything
# that was not a dispatched build of main; the manual one took whatever
# run it was given, so the same questions are asked of the named run
# here, and each one that fails says which it was.
#
# The artifact is not the whole answer. The build job does not wait for
# the test job, so a green artifact can come from a run whose tests
# failed: the presence of an artifact does not prove the tests passed,
# and conclusion=success does.
# GITHUB_REPOSITORY, not the workflow expression for the repository: an
# expression is substituted inside the YAML and nowhere else, so that text in a
# script reaches gh as itself and the call is wrong in a way no parse notices.
run=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$RUN_ID")
branch=$(printf '%s' "$run" | jq -r '.head_branch // ""')
event=$(printf '%s' "$run" | jq -r '.event // ""')
workflow=$(printf '%s' "$run" | jq -r '.path // ""')
workflow_name=$(printf '%s' "$run" | jq -r '.name // ""')
conclusion=$(printf '%s' "$run" | jq -r '.conclusion // ""')
if [ "$branch" != "main" ]; then
  echo "::error::Run $RUN_ID was built from branch '$branch', not main; only a build of main is published."
  exit 1
fi
if [ "$event" != "workflow_dispatch" ]; then
  echo "::error::Run $RUN_ID was started by '$event', not workflow_dispatch; a build nobody asked to publish is not published."
  exit 1
fi
if [ "$workflow" != ".github/workflows/build-windows.yml" ] || [ "$workflow_name" != "Build Windows exe" ]; then
  echo "::error::Run $RUN_ID is '$workflow_name' from '$workflow', not 'Build Windows exe' from .github/workflows/build-windows.yml; only that build is published."
  exit 1
fi
if [ "$conclusion" != "success" ]; then
  echo "::error::Run $RUN_ID finished '$conclusion', not success; a run that did not pass does not publish."
  exit 1
fi
count=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$RUN_ID/artifacts" \
          --jq '[.artifacts[] | select(.name == "SubFlow4-setup")] | length')
if [ "$count" = "0" ]; then
  echo "That build uploaded no installer, so it was not asked to publish binaries. Nothing to publish."
  echo "found=no" >> "$GITHUB_OUTPUT"
else
  echo "found=yes" >> "$GITHUB_OUTPUT"
fi
