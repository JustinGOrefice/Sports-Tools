# Sports Tools

A personal fantasy football and sports betting assistant: start/sit and waiver calls for Sleeper leagues, and the best use of sportsbook promotions.

So far it reads your Sleeper leagues and shows your current lineup in each. The start/sit
calls, waiver targets and betting tools are still to come. [ROADMAP.md](ROADMAP.md) has the
plan, the phases and the legal and compliance rules that all work here follows.

This is a personal project. It is not affiliated with Sleeper, FanDuel, DraftKings or the
NFL, and nothing in it is betting advice. Sports betting is for people aged 21 and over. If
gambling is a problem for you or someone you know, call 1-800-GAMBLER.

## Quick start

```bash
uv sync                       # create .venv with the project and its dev tools
cp .env.example .env          # then set SLEEPER_USERNAME in .env
uv run sports-tools leagues   # your leagues, with each one's starting slots and scoring
uv run sports-tools lineup    # your current lineup and bench in every league
```

`lineup --league <id or part of the name>` shows one league, `--season 2025` looks at
another season, and `--username` overrides the setting. `uv run sports-tools --help` lists
everything.

## Sleeper

The tool reads Sleeper through its [documented API](https://docs.sleeper.com/), which is
read-only and needs no login, so it can never change a lineup or submit a claim. It calls
only documented endpoints and stays far below Sleeper's limit of 1,000 calls a minute.

Responses are cached in your user cache directory, outside the repository: rosters and
matchups for five minutes, leagues for up to an hour, and the player list for a day, as
Sleeper asks. `--refresh` fetches everything again except the player list. Set
`SPORTS_TOOLS_CACHE_DIR` to keep the cache somewhere else.

## Development

```bash
uv run pre-commit install     # once per clone: hooks run on commit and push
uv run pre-commit run --all-files

uv run ruff check --fix && uv run ruff format
uv run mypy
uv run pytest                 # fails below 80% coverage
uv run pytest -m integration --no-cov   # the tests that call Sleeper; skipped otherwise
```

Tests run against synthetic data in Sleeper's format. Real league data is never committed.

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
  sleeper/          the Sleeper client, its models and the lineup view
tests/              pytest tests
scripts/            maintenance scripts
.github/            CI workflows, Dependabot, issue and PR templates, rulesets
```

## License

[MIT](LICENSE)
