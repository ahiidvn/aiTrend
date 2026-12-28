#!/usr/bin/env bash
set -euo pipefail
message="$1"; shift
# Stage only generated directories; never stage source/config edits or secrets.
for path in "$@"; do
  case "$path" in state|output|rejected|reports) ;; *) echo 'Unexpected output path'; exit 1;; esac
done
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
git add -- "$@"
if git diff --cached --quiet; then echo 'No changes to commit'; exit 0; fi
git commit -m "$message (${GITHUB_RUN_ID:-run})"
ref="refs/heads/${GITHUB_REF_NAME:?GitHub default branch required}"
if git push origin "HEAD:$ref"; then exit 0; fi
# Retry only a clean rebase; no force pushes, no automatic conflict resolution.
git fetch origin "$ref"
if ! git rebase FETCH_HEAD; then git rebase --abort || true; echo 'Push conflict; review artifact and Git state'; exit 1; fi
git push origin "HEAD:$ref"
