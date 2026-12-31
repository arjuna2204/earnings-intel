#!/usr/bin/env bash
# Run one step of the daily job without stopping the ones after it, but remember a failure so the
# whole run ends red (the workflow's last step reads the list).
#   scripts/step.sh "what failed, in plain words" command args...
label="$1"
shift
code=0
"$@" || code=$?
if [ "$code" -eq 124 ]; then
  # `timeout` ran out: a planned limit, the rest is picked up tomorrow
  echo "::warning::$label (out of time; continues next run)"
elif [ "$code" -ne 0 ]; then
  echo "::error::$label"
  echo "$label" >> "${RUNNER_TEMP:-/tmp}/failed-steps"
fi
exit 0
