#!/usr/bin/env bash
# One-time setup for a repository created from the template.
#
#   scripts/init.sh <project-name> ["One-line description"] ["Display Name"]
#
# Renames template_app / template-app / Template App everywhere, points links and
# CODEOWNERS at this repository, sets the license year and the commit identity to your
# GitHub noreply address, regenerates uv.lock, installs the git hooks and runs every
# check. It stages the result and deletes itself; review with `git diff --cached`, then
# commit.
set -euo pipefail

die() { echo "error: $*" >&2; exit 1; }
warn() { echo "warning: $*" >&2; }

[[ $# -ge 1 && $# -le 3 ]] || die "usage: scripts/init.sh <project-name> [\"description\"] [\"Display Name\"]"
name="$1"
desc="${2:-}"
[[ "$name" =~ ^[a-z][a-z0-9-]*[a-z0-9]$ ]] \
  || die "project name must be lowercase letters, digits and dashes, like my-tool"
module="${name//-/_}"
display="${3:-$(echo "$name" | tr '-' ' ' | awk '{for (i = 1; i <= NF; i++) $i = toupper(substr($i, 1, 1)) substr($i, 2)} 1')}"

cd "$(git rev-parse --show-toplevel)"
[[ -d src/template_app ]] || die "already initialized (src/template_app is gone)"
command -v uv >/dev/null || die "uv is not installed: https://docs.astral.sh/uv/"

# The GitHub repository this clone belongs to, for links and CODEOWNERS.
slug=""
if command -v gh >/dev/null; then
  slug="$(gh repo view --json nameWithOwner --jq .nameWithOwner 2>/dev/null || true)"
fi
if [[ -z "$slug" ]]; then
  url="$(git remote get-url origin 2>/dev/null || true)"
  if [[ "$url" =~ github\.com[:/]([^/]+)/([^/]+)$ ]]; then
    slug="${BASH_REMATCH[1]}/${BASH_REMATCH[2]%.git}"
  fi
fi
if [[ -z "$slug" ]]; then
  slug="OWNER/$name"
  warn "no GitHub remote found; links use $slug. Fix them in SECURITY.md, .github/ISSUE_TEMPLATE/config.yml and .github/CODEOWNERS."
fi
owner="${slug%%/*}"

echo "Initializing $display ($name, module $module) for $slug"

# Escape a value for the replacement side of a sed s||| expression.
esc() { printf '%s' "$1" | sed -e 's/[\\|&]/\\&/g'; }

mapfile -d '' files < <(git ls-files -z -- . ':!:uv.lock' ':!:scripts/init.sh')
subs=(
  -e "s|JustinGOrefice/project-template|$(esc "$slug")|g"
  -e "s|template_app|$(esc "$module")|g"
  -e "s|template-app|$(esc "$name")|g"
)
if [[ -n "$desc" ]]; then
  subs+=(
    -e "s|Template App: one line on what it does|$(esc "$desc")|g"
    -e "s|One or two sentences on what Template App does and who it's for\.|$(esc "$desc")|g"
  )
fi
subs+=(-e "s|Template App|$(esc "$display")|g")
sed -i "${subs[@]}" "${files[@]}"
sed -i "s|^\* @.*|* @$(esc "$owner")|" .github/CODEOWNERS
git mv src/template_app "src/$module"

# Drop the "Using this template" section from the README.
sed -i '/<!-- template:start -->/,/<!-- template:end -->/d' README.md
cat -s README.md > README.md.tmp && mv README.md.tmp README.md

sed -i -E "s/Copyright \(c\) [0-9]{4}/Copyright (c) $(date +%Y)/" LICENSE

# Commit as the GitHub noreply address, never a personal email.
if command -v gh >/dev/null \
  && user="$(gh api user --jq '[.id, .login, (.name // .login)] | join("\t")' 2>/dev/null)"; then
  IFS=$'\t' read -r id login full_name <<<"$user"
  email="$id+$login@users.noreply.github.com"
  git config user.name "$full_name"
  git config user.email "$email"
  sed -i -E "s|^authors = .*|authors = [{ name = \"$(esc "$full_name")\", email = \"$email\" }]|" pyproject.toml
  sed -i -E "s/Copyright \(c\) ([0-9]{4}) .*/Copyright (c) \1 $(esc "$full_name")/" LICENSE
  echo "Commits will use $full_name <$email>"
else
  warn "gh is not signed in; set user.email to your GitHub noreply address yourself and check the authors in pyproject.toml"
fi

rm -f uv.lock
uv lock --quiet
uv sync --quiet
uv run --quiet pre-commit install
git add -A
uv run pre-commit run --all-files || {
  git add -A
  uv run pre-commit run --all-files
}
uv run pytest -q

git rm -q scripts/init.sh
git add -A
cat <<EOF

Done. Review the staged changes with \`git diff --cached\`, then:

  git commit -m "Initialize $display from template"
  git push
  scripts/github-setup.sh     # repository settings, rulesets, Claude review secret
EOF
