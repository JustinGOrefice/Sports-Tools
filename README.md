# Sports Tools

A personal fantasy football and sports betting assistant: start/sit and waiver calls for Sleeper leagues, and the best use of sportsbook promotions.

Nothing beyond the project skeleton is built yet. [ROADMAP.md](ROADMAP.md) has the plan, the
phases and the legal and compliance rules that all work here follows.

This is a personal project. It is not affiliated with Sleeper, FanDuel, DraftKings or the
NFL, and nothing in it is betting advice. Sports betting is for people aged 21 and over. If
gambling is a problem for you or someone you know, call 1-800-GAMBLER.

## Quick start

```bash
uv sync                       # create .venv with the project and its dev tools
uv run sports-tools --help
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
src/sports_tools/   the package
tests/              pytest tests
scripts/            maintenance scripts
.github/            CI workflows, Dependabot, issue and PR templates, rulesets
```

## License

[MIT](LICENSE)
