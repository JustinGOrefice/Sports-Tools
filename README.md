# Template App

One or two sentences on what Template App does and who it's for.

<!-- template:start -->
## Using this template

This repository is a GitHub template. It sets up a Python 3.15 project managed with uv,
plus the tooling NoNews and Hearth share: ruff, strict mypy, pytest with an 80% coverage
floor, pre-commit with gitleaks, CI, Dependabot with auto-merge, CodeQL, a Claude review
of every pull request, and rulesets that protect `main`.

1. On GitHub, choose **Use this template → Create a new repository**, or run
   `gh repo create <name> --template JustinGOrefice/project-template --private --clone`.
2. In the new clone, run `scripts/init.sh <project-name> "One-line description"`.
   It renames `template_app` / `template-app` / `Template App` everywhere, sets the
   license year and the commit email to your GitHub noreply address, locks and installs
   the dependencies, installs the git hooks, runs every check and deletes itself and
   this section.
3. Set up the Claude review: install the [Claude GitHub App](https://github.com/apps/claude)
   on the repository, make a token with `claude setup-token`, and store it with
   `gh secret set CLAUDE_CODE_OAUTH_TOKEN`. The rulesets require the review, so without
   these no pull request can merge.
4. Commit the result, push, and run `scripts/github-setup.sh` once. It applies the repository
   settings (squash and rebase merges only, auto-merge, the "Update branch" button, delete
   merged branches, Dependabot security updates, secret scanning, the private
   vulnerability reporting that [SECURITY.md](SECURITY.md) points to, and which actions
   workflows may use) and the rulesets in [.github/rulesets/](.github/rulesets/):
   "Protect main" (required checks, resolved threads, no bypass), "Require an approval"
   (one approval, which Dependabot and the repository's admins can bypass) and "Code
   scanning" (no merge while CodeQL finds a high or critical security alert or an error;
   public repositories only). It also checks for the review's secret.

   Admins can bypass only the approval. They need to for a pull request that changes
   `claude-review.yml`: Claude skips it, because the action runs only the copy on `main`.
   Everything else applies to them too.

   Workflows may use GitHub's own actions (`actions/*`, `github/*`), Claude's and the
   `oven-sh/setup-bun` it runs, the owner's, `astral-sh/setup-uv` and
   `dependabot/fetch-metadata`, each pinned to a full commit SHA with its version in a
   comment (`actions/checkout@3d3c42e… # v7.0.1`), so a tag its owner moves changes
   nothing. Dependabot updates the two together. Another action needs adding to that list
   in `github-setup.sh` and in the repository's Actions settings, and pinning the same way.

Not using Python? Delete `src/`, `tests/`, `pyproject.toml`, `uv.lock`, `uv.toml` and
`.python-version`, and replace the Python jobs in `ci.yml`, the local hooks in
`.pre-commit-config.yaml` and the `uv` entry in `dependabot.yml`. The rest is
language-neutral.

**Private repositories on a free plan:** GitHub doesn't enforce rulesets, auto-merge,
CodeQL or dependency review there. The CodeQL and dependency-review jobs skip themselves
on private repositories, and `github-setup.sh` warns about the settings GitHub refuses.
Everything works fully once the repository is public.
<!-- template:end -->

## Quick start

```bash
uv sync                       # create .venv with the project and its dev tools
uv run template-app --help
```

## Development

```bash
uv run pre-commit install     # once per clone: hooks run on commit and push
uv run pre-commit run --all-files

uv run ruff check --fix && uv run ruff format
uv run mypy
uv run pytest                 # fails below 80% coverage
```

Every check runs again in CI. `main` is protected: changes go through a pull request, the
checks must pass, and pull requests are squash-merged. Dependabot opens weekly pull
requests. Minor and patch updates merge themselves once CI passes; majors wait for review,
and so do updates to actions.

Claude reviews each pull request ([claude-review.yml](.github/workflows/claude-review.yml)).
It comments inline on each problem it finds, or approves the pull request if it finds
none. Merging needs that approval and every review thread resolved. Each push starts a
new review, and the approval has to come after the last push. GitHub keeps an earlier
approval when a push leaves the pull request's diff as it was, such as merging `main`
into the branch, so the ruleset asks for the last push to be approved as well. Claude
skips drafts, Dependabot's pull requests and any pull request that changes the workflow
file, because the action runs only the copy on `main`.

## Layout

```
src/template_app/   the package
tests/              pytest tests
scripts/            maintenance scripts
.github/            CI workflows, Dependabot, issue and PR templates, rulesets
```

## License

[MIT](LICENSE)
