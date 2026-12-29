#!/usr/bin/env bash
# Books the next refresh of the profile: a run of profile.yml that first sits out the wait timer
# of the `refresh-timer` environment. GitHub does the waiting, no runner is kept busy.
#
# Nothing is booked
#   - while that environment has no timer (the runs would follow each other without a pause)
#   - while another refresh is on its way already (that one books its own successor)
set -uo pipefail

environment="refresh-timer"
shortest=5 # minutes

timer=$(gh api "repos/$GITHUB_REPOSITORY/environments/$environment" \
  --jq '[.protection_rules[]? | select(.type == "wait_timer") | .wait_timer] | max // 0' 2>/dev/null) || timer=0
if ! [[ "$timer" =~ ^[0-9]+$ ]] || ((timer < shortest)); then
  echo "::notice::No timer of $shortest minutes or more in the environment '$environment':" \
    "the next refresh comes with the next push or from the Profile clock."
  exit 0
fi

coming=$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/profile.yml/runs?per_page=30" \
  --jq '[.workflow_runs[] | select(.status | IN("waiting", "queued", "pending", "requested"))] | length') || coming=0
if [[ "$coming" =~ ^[0-9]+$ ]] && ((coming > 0)); then
  echo "Another refresh is on its way already."
  exit 0
fi

for attempt in 1 2 3; do
  if gh workflow run profile.yml --repo "$GITHUB_REPOSITORY" --ref main -f after_timer=true; then
    echo "The next refresh is booked: it starts in about $timer minutes."
    exit 0
  fi
  sleep $((attempt * 5))
done
echo "::warning::The next refresh could not be booked. The Profile clock starts the chain again."
