#!/usr/bin/env bash
# Runs inside GitHub Actions. Each run lasts about 5 h 35-45 min (the job limit is 6 h): it updates the data
# every minute while NQ is in its 08:00-16:20 New York window on weekdays, every 10 minutes otherwise, and
# before exiting starts the next run itself, so the chain does not depend on GitHub's unreliable scheduler.
# From Friday 16:20 to Sunday 17:00 New York time the chain pauses; the scheduled starts restart it.
# The workflow's concurrency group keeps only one run going at a time.
set -u
REMOTE="https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
START=$(date +%s)
mkdir -p state
git fetch -q --depth=1 origin data 2>/dev/null && git show origin/data:history.json > state/history.json 2>/dev/null \
  || { git fetch -q --depth=1 origin gh-pages 2>/dev/null && git show origin/gh-pages:data/history.json > state/history.json 2>/dev/null; } \
  || echo '{}' > state/history.json

publish() {  # publish DIR to BRANCH as a single fresh commit
  local dir=$1 branch=$2
  ( cd "$dir" && rm -rf .git && git init -q -b "$branch" && git config user.name "nq-live-bot" \
    && git config user.email "nq-live-bot@users.noreply.github.com" && touch .nojekyll && git add -A \
    && git commit -q -m "update $(date -u +%FT%TZ)" && git push -q -f "$REMOTE" "$branch" ) || echo "push to $branch failed"
}

i=0
while true; do
  rm -rf state/out && mkdir -p state/out && cp -r site/. state/out/
  if python engine/live.py state/out state/history.json; then
    cp state/out/data/history.json state/history.json
    rm -rf state/data && mkdir -p state/data && cp state/out/data/*.json state/data/
    publish state/data data
  fi
  hm=$((10#$(TZ=America/New_York date +%H%M))); dow=$(TZ=America/New_York date +%u); el=$(( $(date +%s) - START ))
  weekend=0; { [ "$dow" -eq 6 ] || { [ "$dow" -eq 5 ] && [ "$hm" -ge 1620 ]; } || { [ "$dow" -eq 7 ] && [ "$hm" -lt 1700 ]; }; } && weekend=1
  active=0; [ "$dow" -le 5 ] && [ "$hm" -ge 745 ] && [ "$hm" -lt 1620 ] && active=1
  stop=0; { [ "$el" -gt 20100 ] || [ "$weekend" -eq 1 ]; } && stop=1
  # the full site (with a copy of the data) goes to gh-pages every 10 updates and at the end
  if [ $((i % 10)) -eq 0 ] || [ $stop -eq 1 ]; then [ -f state/out/data/live.json ] && publish state/out gh-pages; fi
  if [ $stop -eq 1 ]; then
    if [ "$weekend" -eq 0 ]; then
      curl -s -o /dev/null -w "started next run: HTTP %{http_code}\n" -X POST -H "Authorization: Bearer ${GH_TOKEN}" \
        -H "Accept: application/vnd.github+json" "https://api.github.com/repos/${GITHUB_REPOSITORY}/actions/workflows/live.yml/dispatches" \
        -d '{"ref":"main"}'
    fi
    break
  fi
  i=$((i+1))
  if [ $active -eq 1 ]; then sleep 50; else sleep 600; fi
done
echo "loop finished after $i iterations"
