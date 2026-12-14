#!/usr/bin/env bash
# Push the data commit at HEAD to $BRANCH, rebasing onto commits that landed during the run.
# This run's fresh data wins on content conflicts (-X theirs = the commit being replayed). A file
# that a code commit removed meanwhile (modify/delete conflict) stays removed: -X theirs cannot
# settle those, and the run that removed it no longer writes it.
# Prints pushed=true to $GITHUB_OUTPUT on success; exits 1 after 3 failed attempts.
set -u
BRANCH="${BRANCH:?BRANCH is required}"

rebase_onto_branch() {
  git rebase -X theirs "origin/$BRANCH" && return 0
  local gone
  gone=$(git status --porcelain | awk '$1 == "DU" || $1 == "UD" {print $2}')
  [ -n "$gone" ] || return 1
  echo "removed upstream, kept removed: $gone"
  echo "$gone" | xargs git rm -q --
  # anything still unmerged means a conflict this script does not know how to settle
  [ -z "$(git diff --name-only --diff-filter=U)" ] || return 1
  GIT_EDITOR=true git rebase --continue
}

for i in 1 2 3; do
  git fetch --unshallow origin "$BRANCH" 2>/dev/null || git fetch origin "$BRANCH"
  if rebase_onto_branch && git push origin "HEAD:$BRANCH"; then
    [ -n "${GITHUB_OUTPUT:-}" ] && echo "pushed=true" >> "$GITHUB_OUTPUT"
    exit 0
  fi
  git rebase --abort 2>/dev/null || true
  sleep $((i * 10))
done
echo "could not push the data commit after 3 attempts"
exit 1
