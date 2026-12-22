#!/usr/bin/env bash
# already-checked.sh <workflow file>
#
# For a push to main. Prints "skip=true" when the pull request that this commit merges had the
# very same files and its run of <workflow file> passed: running the same tests on the same
# files again would only take machines from other checks. Prints nothing in every other case,
# also when GitHub cannot be asked, so the checks then run.
#
# Needs GH_TOKEN, GITHUB_REPOSITORY and GITHUB_SHA. It only reads.
set -euo pipefail

repo="repos/${GITHUB_REPOSITORY}"
head=$(gh api "${repo}/commits/${GITHUB_SHA}/pulls" \
  --jq "[.[] | select(.merge_commit_sha == \"${GITHUB_SHA}\")][0].head.sha // empty") || exit 0
[ -n "$head" ] || { echo "No merged pull request found: run the checks." >&2; exit 0; }

merged=$(gh api "${repo}/git/commits/${GITHUB_SHA}" --jq .tree.sha) || exit 0
checked=$(gh api "${repo}/git/commits/${head}" --jq .tree.sha) || exit 0
[ "$merged" = "$checked" ] || { echo "main has other files too: run the checks." >&2; exit 0; }

result=$(gh api "${repo}/actions/workflows/$1/runs?head_sha=${head}&event=pull_request&per_page=1" \
  --jq '.workflow_runs[0].conclusion // empty') || exit 0
[ "$result" = success ] || { echo "The pull request has no passed run: run the checks." >&2; exit 0; }

echo "These files passed in the pull request (${head})." >&2
echo "skip=true"
