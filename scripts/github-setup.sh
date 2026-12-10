#!/usr/bin/env bash
# Apply the repository settings and the rulesets in .github/rulesets/ to this clone's
# GitHub repository, and check for the Claude review's secret. Safe to re-run: it updates
# each ruleset in place when it already exists.
#
#   scripts/github-setup.sh
#
# Run it after the first push, so the default branch exists. Settings that GitHub
# refuses (rulesets and auto-merge on a private repository with a free plan, for
# example) are reported as warnings and the rest still apply.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
command -v gh >/dev/null || { echo "error: gh is not installed" >&2; exit 1; }

repo="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
visibility="$(gh repo view --json visibility --jq .visibility)"
echo "Configuring $repo ($visibility)"

failed=0
# GitHub refused a setting, which on a private repository usually means a paid plan.
refused=0
step() {
  local what="$1"; shift
  local out
  if out="$("$@" 2>&1)"; then
    echo "  ok    $what"
  else
    echo "  FAIL  $what: $(head -n 1 <<<"$out")"
    failed=1
    refused=1
  fi
}

step "merge settings (squash or rebase, auto-merge, update branch, delete merged branches)" \
  gh api --method PATCH "repos/$repo" --silent \
    -F allow_squash_merge=true -F allow_merge_commit=false -F allow_rebase_merge=true \
    -F allow_auto_merge=true -F allow_update_branch=true -F delete_branch_on_merge=true \
    -f squash_merge_commit_title=PR_TITLE -f squash_merge_commit_message=PR_BODY

# Workflows may use only GitHub's own actions, Claude's (with setup-bun, which it runs),
# the owner's, and the two third-party ones the workflows need: setup-uv, and
# fetch-metadata for Dependabot's auto-merge (not under the actions or github accounts
# that github_owned_allowed covers).
owner="${repo%%/*}"
# Each must also be pinned to a full commit SHA, as the workflows are, so a tag its
# owner moves can't change what runs.
step "allowed actions (GitHub's, Claude's, $owner's, setup-bun, setup-uv, fetch-metadata; pinned)" \
  gh api --method PUT "repos/$repo/actions/permissions" --silent \
    -F enabled=true -f allowed_actions=selected -F sha_pinning_required=true
step "allowed actions list" \
  gh api --method PUT "repos/$repo/actions/permissions/selected-actions" --silent --input - <<EOF
{"github_owned_allowed": true, "verified_allowed": false,
 "patterns_allowed": ["anthropics/claude-code-action@*", "oven-sh/setup-bun@*",
                      "astral-sh/setup-uv@*",
                      "dependabot/fetch-metadata@*", "$owner/*"]}
EOF

step "Dependabot alerts" gh api --method PUT "repos/$repo/vulnerability-alerts" --silent
step "Dependabot security updates" gh api --method PUT "repos/$repo/automated-security-fixes" --silent

step "secret scanning and push protection" \
  gh api --method PATCH "repos/$repo" --silent --input - <<'EOF'
{"security_and_analysis": {"secret_scanning": {"status": "enabled"},
                           "secret_scanning_push_protection": {"status": "enabled"}}}
EOF

# SECURITY.md asks for reports through this. GitHub offers it on public repositories only.
if [[ "$visibility" == "PUBLIC" ]]; then
  step "private vulnerability reporting" \
    gh api --method PUT "repos/$repo/private-vulnerability-reporting" --silent
else
  echo "  skip  private vulnerability reporting: public repositories only"
fi

for ruleset in .github/rulesets/*.json; do
  name="$(sed -n -E 's/^  "name": "(.*)",$/\1/p' "$ruleset")"
  # On an error, gh still prints the error body to stdout, so keep the output only on success.
  if ! id="$(gh api "repos/$repo/rulesets" --jq ".[] | select(.name == \"$name\") | .id" 2>/dev/null)"; then
    id=""
  fi
  # CodeQL skips itself on a private repository (codeql.yml), and this rule would then
  # wait for its results and block every merge, with no bypass. So a repository that is
  # private has it removed, if it had it from being public. Re-run once it is public.
  if [[ "$name" == "Code scanning" && "$visibility" != "PUBLIC" ]]; then
    if [[ -n "$id" ]]; then
      step "ruleset \"$name\" (removed: CodeQL doesn't run on private repositories)" \
        gh api --method DELETE "repos/$repo/rulesets/$id" --silent
    else
      echo "  skip  ruleset \"$name\": CodeQL doesn't run on private repositories"
    fi
    continue
  fi
  if [[ -n "$id" ]]; then
    step "ruleset \"$name\" (update)" gh api --method PUT "repos/$repo/rulesets/$id" --silent --input "$ruleset"
  else
    step "ruleset \"$name\" (create)" gh api --method POST "repos/$repo/rulesets" --silent --input "$ruleset"
  fi
done

# The rulesets require Claude's review (.github/workflows/claude-review.yml), which can't
# run without this secret. The Claude GitHub App can't be checked from here.
if gh secret list --json name --jq '.[].name' 2>/dev/null | grep -qx CLAUDE_CODE_OAUTH_TOKEN; then
  echo "  ok    secret CLAUDE_CODE_OAUTH_TOKEN for the Claude review"
else
  cat <<'EOF'
  FAIL  secret CLAUDE_CODE_OAUTH_TOKEN is missing, so the required Claude review fails and
        no pull request can merge. Make a token with `claude setup-token`, then run
        `gh secret set CLAUDE_CODE_OAUTH_TOKEN`. Also install the Claude GitHub App on the
        repository: https://github.com/apps/claude
EOF
  failed=1
fi

# GitHub can accept allow_auto_merge without turning it on, so read it back.
if [[ "$(gh api "repos/$repo" --jq .allow_auto_merge)" != "true" ]]; then
  echo "  FAIL  auto-merge is still off, so Dependabot updates won't merge themselves"
  failed=1
  refused=1
fi

if [[ $refused -ne 0 && "$visibility" != "PUBLIC" ]]; then
  cat <<'EOF'

Some settings were refused. On a private repository GitHub needs a paid plan for rulesets
and auto-merge (GitHub Pro or Team) and for secret scanning (Secret Protection). They
apply once the repository is public; re-run this script after changing visibility.
EOF
fi
exit $failed
