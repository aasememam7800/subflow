set -euo pipefail
if [ "$EVENT_NAME" = "workflow_dispatch" ]; then
  run_id="$DISPATCH_RUN_ID"
else
  run_id="$TRIGGERING_RUN_ID"
fi
case "$run_id" in
  ''|*[!0-9]*)
    echo "::error::That is not a run id: '$run_id'. Give the number of a finished Build Windows exe run."
    exit 1
    ;;
esac
echo "run_id=$run_id" >> "$GITHUB_OUTPUT"
