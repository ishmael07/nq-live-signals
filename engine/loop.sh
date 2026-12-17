#!/usr/bin/env bash
# Runs inside GitHub Actions. Updates the data every minute from start until 16:20 New York time
# (or close to the 6-hour job limit), then exits. Several scheduled starts a day act as backups:
# the workflow's concurrency group keeps only one loop running at a time.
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
  stop=0; { [ "$dow" -gt 5 ] || [ "$hm" -lt 745 ] || [ "$hm" -ge 1620 ] || [ "$el" -gt 20400 ]; } && stop=1
  # the full site (with a copy of the data) goes to gh-pages every 10 minutes and at the end
  if [ $((i % 10)) -eq 0 ] || [ $stop -eq 1 ]; then [ -f state/out/data/live.json ] && publish state/out gh-pages; fi
  [ $stop -eq 1 ] && break
  i=$((i+1)); sleep 50
done
echo "loop finished after $i iterations"
