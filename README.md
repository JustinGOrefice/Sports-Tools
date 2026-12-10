# Sports Tools

A personal fantasy football and sports betting assistant: start/sit and waiver calls for Sleeper leagues, and the best use of sportsbook promotions.

So far it reads your Sleeper leagues, shows your current lineup in each and projects each
of your players' points under that league's scoring. The start/sit calls, waiver targets
and betting tools are still to come. [ROADMAP.md](ROADMAP.md) has the plan, the phases and
the legal and compliance rules that all work here follows.

This is a personal project. It is not affiliated with Sleeper, FanDuel, DraftKings, the NFL
or nflverse, and nothing in it is betting advice. Sports betting is for people aged 21 and over. If
gambling is a problem for you or someone you know, call 1-800-GAMBLER.

## Quick start

```bash
uv sync                       # create .venv with the project and its dev tools
cp .env.example .env          # then set SLEEPER_USERNAME in .env
uv run sports-tools leagues   # your leagues, with each one's starting slots and scoring
uv run sports-tools lineup    # your current lineup and bench in every league
uv run sports-tools projections   # projected points this week for each of your players
```

`--league <id or part of the name>` shows one league, `--season 2025` looks at another
season, and `--username` overrides the setting. `projections --week 15` projects another
week. `uv run sports-tools --help` lists everything.

## Sleeper

The tool reads Sleeper through its [documented API](https://docs.sleeper.com/), which is
read-only and needs no login, so it can never change a lineup or submit a claim. It calls
only documented endpoints and stays far below Sleeper's limit of 1,000 calls a minute.

Responses are cached in your user cache directory, outside the repository: rosters and
matchups for five minutes, leagues for up to an hour, and the player list for a day, as
Sleeper asks. `--refresh` fetches everything again except the player list. Set
`SPORTS_TOOLS_CACHE_DIR` to keep the cache somewhere else.

## Projections

`sports-tools projections` lists your players in each league, highest projection first,
with the opponent, the projected points and how far such projections usually miss. With
made-up players:

```
Synthetic League (2026), week 15: Synthetic Squad
  Now         Player                                      Opp   Points   +/-  Games
  QB          Quinn Backer (QB, KC)                       DAL     18.2   6.4     14
  BN          Flex Option (WR, GB) [Questionable]         @DET    10.9   5.1     14
  IR          Hurt Runner (RB, SEA) [IR]                  bye
```

- **Points** are what the player is expected to score under that league's own scoring
  rules, if he plays. The projection is a baseline built here from past results: the
  average of his games this season and last, weighted towards the latest, pulled a little
  towards the average for his position, and adjusted by up to 10% for the points the
  betting lines expect from his team. It does not know about injuries, snap counts or the
  opposing defence, so it is slow to notice a change in a player's role.
- **+/-** is one standard deviation: how far past projections of that size, for that
  position, missed under the same scoring. It is measured by projecting each earlier week
  from only what was known before it.
- **Games** is how many past games the projection rests on.

These figures have not been checked for calibration yet, so treat them as estimates.
Quarterbacks, running backs, receivers, tight ends and kickers are projected. Team
defences and individual defenders are not.

The statistics and schedules come from [nflverse](https://github.com/nflverse), which
publishes them under [CC BY 4.0](https://github.com/nflverse/nflverse-data/blob/main/LICENSE.md),
and are read with [nflreadpy](https://pypi.org/project/nflreadpy/). The table that links
nflverse players to Sleeper's comes from
[DynastyProcess](https://github.com/dynastyprocess/data). The downloads are kept for up to
a day in your user cache directory, outside the repository, so the first run of a day is
slower than the rest.

## Development

```bash
uv run pre-commit install     # once per clone: hooks run on commit and push
uv run pre-commit run --all-files

uv run ruff check --fix && uv run ruff format
uv run mypy
uv run pytest                 # fails below 80% coverage
uv run pytest -m integration --no-cov   # the tests that call Sleeper and nflverse
```

Tests run against synthetic data in Sleeper's and nflverse's formats. Real league data and
provider responses are never committed. The integration tests are skipped unless asked for.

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
  projections/      past results from nflverse, the baseline projection and its spread
tests/              pytest tests
scripts/            maintenance scripts
.github/            CI workflows, Dependabot, issue and PR templates, rulesets
```

## License

[MIT](LICENSE)
