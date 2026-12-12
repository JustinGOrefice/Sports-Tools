# Roadmap

Sports Tools is a personal fantasy football and sports betting assistant. It reads the owner's
Sleeper leagues and recommends who to start, who to sit and who to pick up, each with a
confidence figure. It also works out the best use of FanDuel and DraftKings promotions and
finds bets priced better than the market. It runs from the command line and as one web app
that installs on a phone.

**Status on 2026-12-12:** Phases 0 and 1 are done. Phases 2 to 7 each have a first version
built and merged: the projections and the start/sit engine, the waiver targets, the web
app, served from the owner's computer and installed on a phone over https, the odds client
and the promotion maximizer, the smart bets and the bet log, and the backtest with a second
projection source beside the baseline. The performance review, which is outside the
numbered phases, grades the owner's lineups, draft picks, trades and waiver moves, on the
command line, on the web app's Review page and, with `review --html`, as one page. None of
Phases 2 to 7 is marked done, because each section below still lists what is left. Most of
that is running what is built. The Sleeper commands, the backtest and the performance
review have been run on real data. On 2026-12-11 so were `start-sit`, `waivers`, `alerts`,
`matchups`, `playoffs`, `exposure` and `smart-bets`; the bet log, with the owner's bankroll
rules and a first real bet, settled that night; the web app, in Chrome on a computer and
installed on an Android phone; and `promos`, with the example promotions and then with the
owner's own. Still to come are a look at the start/sit page and a league's own page on a
phone, the app on an iPhone, and a closing price. Three of the extras are built: lineup
alerts, the chance to win a week's matchup, which since 2026-12-12 covers a playoff round
of two weeks as a whole, and the exposure view, all three in the web app as well. The
chances to make each league's playoffs and to win its title follow the second, on the
command line and in the web app. Not built yet are a login for the web app
([#68](https://github.com/JustinGOrefice/Sports-Tools/issues/68)), hosting, the scheduled
jobs and notifications that wait for them, and the other extras.

On 2026-12-10 the template was initialized as `sports-tools`, and the facts the first draft
could not check were read from the providers' own pages. The owner chose the projection
source and the odds provider, accepted the reading of Sleeper's terms and read the
sportsbooks' Pennsylvania terms. The repository's settings and rulesets were applied, and the
Sleeper connection was merged.

## What the research changed

Three findings from 2026-12-10 shape the plan. The second one changes a stated goal.

1. **Sleeper fits well.** Its API is public, read-only and needs no login: a username leads to
   the leagues, rosters, matchups, scoring settings and trending adds and drops. Two
   consequences follow. The tool can never set a lineup or submit a waiver claim, so it
   recommends and the owner makes the move in Sleeper. And projections are not part of the
   documented API, so they need a separate source.
2. **FanDuel and DraftKings cannot be connected to.** Neither offers a public API for customer
   accounts, and both terms of use prohibit automated access and scraping. A tool that logs in
   for the owner puts both accounts at risk of closure. The replacement has three parts:
   - Odds come from a licensed odds-data provider that carries both books.
   - Promotions are entered by hand, because they are specific to an account and only visible
     when logged in.
   - Bets are logged by hand or imported from a CSV file.
3. **A native store app is the expensive path.** Apple requires licensing and geo-restriction
   for real-money gaming apps (guideline 5.3.4). This tool takes no bets and the guidelines do
   not address information-only betting tools, but developers report reviewers treating betting
   tips and predictions as gambling content. The plan is one responsive web app that installs
   to the home screen (a PWA), with a native wrapper considered only after the tool is useful.

The first draft checked these points through search results and Apple's guideline page.
Phase 0 then read Sleeper's documentation and terms, the odds providers' pages and Google
Play's gambling policy, and "Phase 0 findings" records what they say. The findings confirm
the first and third points and add one change: no free, documented source of projections at
the statistic level exists, so the start/sit engine needs a baseline projection of its own.
The sportsbooks' Pennsylvania terms could not be opened by an automated reader, so the owner
read them and found nothing against the second point. Sources are listed at the end.

## Scope

This is a personal tool for one person: the owner, with their own leagues and their own
sportsbook accounts. Opening it to other people would raise its own legal questions (gambling
advertising rules, redistribution terms for odds data, app store review) and is not planned.

The owner bets in Pennsylvania, where online sports betting is legal for people aged 21 and
over who are physically in the state, and where FanDuel and DraftKings both operate. Only
promotions and markets offered in Pennsylvania are considered.

Paid services start on their free tiers: odds data, projections and hosting. Each is upgraded
only when a limit named under "Decisions" is reached.

The tool will not:

- log in to, scrape or place bets on any sportsbook;
- change anything in Sleeper;
- store sportsbook credentials. The only secrets are data-provider API keys in `.env`.

## Legal and compliance

Following the law is a requirement for every phase, and this repository is public. The rules
below apply to all work here. They are not legal advice. They rest on regulator and tax-agency
pages and on search results read on 2026-12-10, and
[#11](https://github.com/JustinGOrefice/Sports-Tools/issues/11) confirms each one against its
primary source before the phase that depends on it.

| Rule | Reason |
|------|--------|
| Every bet is placed by the owner, by hand, in their own account, while in Pennsylvania | Pennsylvania prohibits betting on behalf of another person and letting anyone else use an account (58 Pa. Code §§ 1401a.7 and 1408a.4) |
| The tool covers one person's own accounts. It has no features for other people's bets or for a second account at a book | The same regulations |
| No automated access to a sportsbook and no stored sportsbook credentials | The sportsbooks' terms of use |
| Each promotion is used within its own terms, which are entered with it. Hedge suggestions were held back until both books' terms had been read, which the owner did on 2026-12-10 | Hedging appears to be legal in regulated states, but a book's terms may restrict it |
| Data comes from documented sources, within their terms and licences, with attribution where asked. Undocumented endpoints are used only if the provider's terms allow it | Sleeper's terms of use, the odds provider's terms and the CC BY 4.0 licence on nflverse data |
| Sleeper is read only through its documented API, for non-commercial use, without a login, under 1,000 calls a minute, with the player list fetched at most once a day and Sleeper credited wherever its trending data is shown | Sleeper's API documentation allows this much. Its Terms of Use prohibit automated access to its apps and website without written consent |
| No real data is committed: no league or league-mate names, no bet records and no provider responses. Test fixtures are synthetic | The repository is public, league-mates' data is theirs, and providers restrict redistribution |
| No team, league or sportsbook logos, and nothing that implies affiliation | Trademarks |
| No public picks, affiliate links or promotion of sportsbooks | Gambling advertising and affiliate rules, which a personal tool stays outside of |
| The bet log records every bet in full. The tool reports totals and does not calculate tax owed | Winnings are taxable federally and in Pennsylvania, and losses offset winnings only when they can be substantiated |

## How the confidence percentage works

Every start/sit call carries a percentage, so it needs a definition that can be tested.

- Each player gets a projected points distribution under that league's own scoring rules: an
  expected score and a spread around it.
- The confidence in "start A over B" is the probability that A outscores B that week. A call
  near 50% is a coin flip and the tool says so.
- In version 1 the spread comes from how wrong past projections have been, by position and
  projection size, times a setting that the Phase 7 backtest fits. The setting is 1.06.
- Two players in the same game are linked by a second setting, the correlation between
  their scores. The Phase 7 backtest measures it, and it is 0: their scores are
  independent.
- Phase 7 measures calibration against past seasons: of all the calls labelled 70%, about 70%
  should have been right. The backtest now does this on made-up leagues, for players who went
  on to play. The percentages are still estimates: the owner's own rosters, injuries and late
  scratches are outside what it checks.

## Phases

Sizes are rough, for part-time work: S is a few days, M is one to two weeks, L is several weeks.

| # | Phase | Size | Done when | Issue | Status |
|---|-------|------|-----------|-------|--------|
| 0 | Foundations and decisions | S | Template initialized, projection source and odds provider chosen, unchecked facts confirmed | [#2](https://github.com/JustinGOrefice/Sports-Tools/issues/2) | Done |
| 1 | Sleeper connection | S | One command lists every league and current lineup for a username | [#3](https://github.com/JustinGOrefice/Sports-Tools/issues/3) | Done |
| 2 | Start/sit engine | M | A weekly report per league gives the recommended lineup with a confidence for each call | [#4](https://github.com/JustinGOrefice/Sports-Tools/issues/4) | In progress |
| 3 | Waiver wire | S | Each league gets ranked pickups with a drop for each, or "no move this week" | [#5](https://github.com/JustinGOrefice/Sports-Tools/issues/5) | In progress |
| 4 | Web app | L | The same reports are usable from a phone browser and install to the home screen | [#6](https://github.com/JustinGOrefice/Sports-Tools/issues/6) | In progress |
| 5 | Odds and promotion maximizer | M | Each active promotion gets a recommended play and its expected value in dollars | [#7](https://github.com/JustinGOrefice/Sports-Tools/issues/7) | In progress |
| 6 | Smart bets and tracking | M | A list of bets priced better than fair value, with stakes, and a log that scores past bets | [#8](https://github.com/JustinGOrefice/Sports-Tools/issues/8) | In progress |
| 7 | Model quality | L | Confidence figures are calibrated against past seasons and the results are published in the app | [#9](https://github.com/JustinGOrefice/Sports-Tools/issues/9) | In progress |
| 8 | Extras | — | See "Other features worth building" | [#10](https://github.com/JustinGOrefice/Sports-Tools/issues/10) | In progress |

Phases 1 to 3 build on each other. Phases 5 and 6 depend only on Phase 0, so they can start
whenever betting is more useful than fantasy work.

### Phase 0: Foundations and decisions

Done on 2026-12-10, with the results under "Phase 0 findings":

- The template was initialized with `scripts/init.sh sports-tools`, and every check passes.
- Sleeper's rate limit, its attribution request and its terms were read. This covers the
  Sleeper check in [#11](https://github.com/JustinGOrefice/Sports-Tools/issues/11) that gates
  Phase 1.
- Projection sources were compared, and their licences were read.
- Odds providers were compared, with each one's coverage, free quota and way of counting use.
- Google Play's gambling policy was read.
- The owner read the FanDuel and DraftKings terms for Pennsylvania.
- The owner settled the projection source, the odds provider and the reading of Sleeper's
  terms, as "Decisions" records.
- The owner installed the Claude GitHub App and stored the review token, and
  `scripts/github-setup.sh` applied the repository settings and the rulesets in
  `.github/rulesets/`. Claude now reviews every pull request, and `main` requires its
  approval and every check.

One point applies to any new environment. A restricted development or CI environment has to
allow the data hosts: `api.sleeper.app`, `api.the-odds-api.com`, the hosts `nflreadpy`
downloads from, and `releases.astral.sh`, which uv downloads Python 3.15 from. Nothing is
blocked on the owner's machine.

### Phase 1: Sleeper connection

- A typed client for users, leagues, rosters, matchups, league settings, the player list and
  trending players, with caching, retries and a rate limiter set well below Sleeper's 1,000
  calls a minute. The player list is about 5 MB and is fetched at most once a day. Only
  endpoints in Sleeper's documentation are called.
- Models for each league's scoring settings and roster slots, since both differ by league.
- Tests run against synthetic responses in Sleeper's format, so no real league data is
  committed. Live calls sit behind the `integration` marker that `pyproject.toml` already
  defines.

Built on 2026-12-10, in `src/sports_tools/sleeper/`:

- `sports-tools leagues` lists a username's leagues, and `sports-tools lineup` shows the
  current lineup and bench in each. The username comes from `SLEEPER_USERNAME` in `.env`.
- The client allows itself 100 calls a minute, a tenth of Sleeper's limit. It retries a
  failed call up to three times and caches every response in the user's cache directory,
  outside the repository.
- The season state, the player list and the trending adds were read from the real API, and
  all 12,229 players parsed. Both commands have since been run against the owner's account,
  and each league's slots, bench, reserve and taxi squad came out as Sleeper gives them.

### Phase 2: Start/sit engine

- Projection sources sit behind one interface so a source can be swapped without touching the
  rest. Projections must be at the statistic level (yards, catches, touchdowns), because points
  have to be recomputed under each league's scoring.
- Phase 0 found no free, documented source of projections at that level. The first source
  is a baseline built here from nflverse results, as "Phase 0 findings" describes.
- A lineup optimizer fills every slot, including flex and superflex, to maximize expected
  points.
- Each decision reports the confidence defined above, plus the main reasons behind it.
- Injury status, bye weeks and players whose games have already started are respected.
- Output is a CLI command and a single HTML report, so it is readable on a phone before the
  web app exists.

Built so far, on 2026-12-10, in `src/sports_tools/projections/`:

- `sports-tools projections` lists the owner's players in each league with their projected
  points under that league's scoring, the spread around each and the opponent.
- The nflverse adapter reads two seasons of player statistics and schedules through
  `nflreadpy`, which is now a dependency, and keeps them in the user's cache directory. It
  turns each game into a stat line in Sleeper's stat names, so a league's scoring settings
  score it directly. Players are matched to Sleeper ids with DynastyProcess's id table,
  as "Projection sources" describes. For 2025 and 2026 it matched 786 players and missed 17.
- The baseline projects each statistic as the average of a player's games this season and
  last, weighted towards the latest, pulled towards the average for his position, and
  scaled by up to 10% for the points the betting lines expect from his team.
- Every source meets one interface in `projections/base.py`: it projects each player's
  stat line for a week, and `projections/scoring.py` turns that into expected points and a
  spread under a league's scoring. The baseline was the only source until the usage
  model of Phase 7 joined it on 2026-12-11, and the outlook and the spread work with
  either.
- The spread is the typical miss (root mean square) of the source's own past projections,
  by position and projection size. It is measured under each league's scoring, projecting
  each earlier week from only what was known before it.
- The baseline's settings were compared on 25 weeks, from week 4 of 2025 to week 13 of
  2026, with half a point per reception. They matter little: for players projected for 5
  points or more, the typical miss was between 6.8 and 6.9 points whatever the setting. The
  adjustment for expected team points helped only when it was limited to 10%.

What the baseline leaves out:

- Snap counts, injuries and the opposing defence, so it is slow to notice a change in a
  player's role. The usage model of Phase 7 takes in snap counts and the opposing defence;
  injuries are [#79](https://github.com/JustinGOrefice/Sports-Tools/issues/79).
- Team defences and individual defenders. None of the owner's leagues uses them.
- Week 1 before a season starts. It asks nflverse for the season's statistics, which are
  not published until games are played. This has not been tried, and it needs handling
  before the 2027 season ([#75](https://github.com/JustinGOrefice/Sports-Tools/issues/75)).

Built on 2026-12-10, in `src/sports_tools/lineup/`:

- `sports-tools start-sit` recommends a lineup for each league, lists the changes from the
  current one and prints every call with its confidence and reasons. `--html FILE` writes
  the same report as one HTML page that loads nothing, so it opens from a file on a phone.
- The optimizer treats the lineup as an assignment problem and solves it exactly, so a
  flex or superflex slot never takes a player who is worth more in another slot. Lineups
  worth the same are settled in favour of the one that keeps the most current starters
  starting, and then the one that leaves the most of them in their slots.
- A change is a player coming into the lineup or going out of it. A starter who stays in
  it is never a change, whichever slot he ends up in. When the player coming in only
  fits a slot another starter holds, that starter's move is listed under the change it
  makes room for, in the reports and in the web app.
- The confidence in a call is the probability that the starter outscores the best
  alternative: the player who would come into the lineup if the starter were taken out,
  which is not always a player of the same position. Both scores are treated as normal,
  with the projection's spread as the standard deviation. They are independent, except
  that two players in the same game are linked by `SAME_GAME_LINK`, which is 0. A call
  within 5 percentage points of 50% is labelled a coin flip, and the report says what
  the Phase 7 backtest checks about the figures and what it does not.
- The reasons come from the outlook: the gap to the alternative, how that gap compares
  with the spread, who a new starter replaces and why, an injury status to check before
  kickoff, and a projection that rests on fewer than four games.
- A player whose game has kicked off is locked where he is. A player on a bye, or listed
  as out, doubtful, on injured reserve or suspended, is not started. A questionable
  player stays eligible at his full projection, with a warning and the player to start
  if he sits.
- A starter without a projection, such as a team defence, is left where the owner has
  him. A bench player without one only fills a slot that would otherwise be empty.

What the lineup engine leaves out:

- Players on the reserve and taxi lists. Starting one takes a roster move first.
- The chance that a questionable player sits. His projection is not discounted.
- A second position. The outlook carries one position for each player, so a player
  Sleeper lists at two is only moved into slots for the first. He is never moved out of
  a slot Sleeper already has him in.
- A link between two players in the same game other than 0. Phase 7 measured it and
  found none, so `SAME_GAME_LINK` holds the scores independent.
- Reasons from inside the projection, such as a player's recent usage or his team's
  expected points. The outlook does not carry them yet.

The owner ran `start-sit` against his leagues on 2026-12-11, with the baseline and with
the usage model, in a week whose Thursday game had been played. The sums were checked
there: each lineup's projected total is the sum of its starters, the changes add up to the
gap between the two totals, and each call's alternative is the player who would come in.
Players in the game already played were locked, and players on injured reserve were not
started. No result of that run is recorded here, because it is real league data. It showed
two things:

- A change is listed even when the call behind it is a coin flip. Several of the changes
  were worth a few tenths of a point at about 50%. The waiver targets leave a coin flip
  out, and the lineup's changes do not. The owner decided on 2026-12-11 to keep such a
  change and mark it. Each change now carries the probability that the player coming in
  outscores the one going out, and the list says "a coin flip" when that is within the
  coin-flip range. The recommended lineup is as it was, so the backtest and the review of
  past lineups are untouched. Leaving the change out was the other choice, and it would
  have changed both.
- A call just inside the coin-flip range and one just outside it can both print as 55%,
  one labelled a coin flip and one not, because the label is decided before rounding.
  This is left as it is.

It was run again that day once the changes were marked, and the two that were coin flips
said so, on the command line and in the service's answer.

Still to do: look at the page on a phone.

### Phase 3: Waiver wire

- The free-agent pool for a league is every player minus the ones on its rosters.
- Ranking combines next-week and rest-of-season value, the owner's weakest positions, upcoming
  byes and Sleeper's trending adds.
- Each target is paired with the player to drop, and with a suggested bid where the league
  uses a waiver budget.
- "No move this week" is a normal result when nobody available clearly beats the bench.

Built on 2026-12-10, in `src/sports_tools/waivers/`:

- `sports-tools waivers` lists up to five targets for each league, best first, each with
  the player to drop, a suggested bid and the reasons. `--html FILE`, on this command and
  on `start-sit`, writes one page with each team's lineup and its waiver targets under it.
- The pool is every player Sleeper lists who has an NFL team, plays a position the league
  can start and is on none of the league's rosters, reserve and taxi lists included.
- A target's value is the expected points the move adds to the team's best lineup, summed
  from the current week to week 17. The lineups are the start/sit engine's. That one
  figure covers the four things the ranking was to combine, apart from trending adds:
  this week and the rest of the season are both in the sum, a free agent at the team's
  weakest position adds the most, and a bye on either side changes what he adds.
- The drop is the player whose loss costs the lineup least once the target is on the
  team, and among players who cost nothing, the one projected for the fewest points. A
  team with an open roster spot drops nobody. A player with no projection, one ruled out
  by injury and one whose game has started are never the drop.
- A target is listed only when the move adds points and the probability that it does is
  outside the coin-flip range of the start/sit calls. That probability treats the gain
  as normal, with the spreads of the players who enter or leave the lineup each week.
  Otherwise the result is "No move this week".
- The bid is a rule of thumb: the pickup's share of the lineup's expected points over
  those weeks, times five, capped at half of the budget left, and at least $1.
- Sleeper's trending adds are not points, so they are not mixed into the value. They
  settle a tie, they are given as a reason, and the most-added free agents who are not
  targets are listed apart with why: listed as out, no projection, or not rated. Sleeper
  is credited wherever they are shown.
- A team's player listed as out or doubtful this week counts in full in later weeks. A
  free agent ruled out by injury is not a target, because when he returns is unknown.

What the waiver engine leaves out:

- Depth. A dropped player's worth as cover for an injury is not counted, and neither is
  a pickup who would only sit on the bench.
- Injured free agents worth stashing, and any return date.
- Two moves together. Each target is judged alone against the roster as it is, so two
  targets can share a drop.
- Whether a free agent is on waivers or free to add at once. Sleeper's API does not say.
- How the league bids, and what a waiver priority is worth in leagues without a budget.
- The league's own playoff weeks. The last week counted is 17 for every league.
- Next season. Keeper and dynasty leagues get a warning that a drop can cost more than
  it shows.

[#82](https://github.com/JustinGOrefice/Sports-Tools/issues/82) tracks all but the last,
which waits on the player values of
[#1](https://github.com/JustinGOrefice/Sports-Tools/issues/1).

The owner ran it against his leagues on 2026-12-11. The sums held: a target's points are
the sum of its weeks, and a week in which the starter it replaces was already locked did
not count. One league showed a fault, fixed the same day. It drops a team each week, the
owner's team was out, and Sleeper showed it without players, as the performance review
had found. `start-sit` said that the team had no players, and `waivers` still listed
pickups for it, each with a bid. A team with no players now gets no targets and is told
why, on the command line, on the HTML page and in the web app, and nothing is projected
for it. No result of that run is recorded here.

### Phase 4: Web app

- A FastAPI service exposes the engine. A React and TypeScript front end in `web/` is built as
  a PWA.
- Screens: an all-leagues dashboard, a league page with lineup and waivers, and settings.
- Data starts in SQLite and moves to Postgres only if the tool gains more users.
- A login protects the deployed app, since it will hold the bet log and bankroll.
- Scheduled jobs refresh players and projections. A weekly digest and a pre-kickoff alert go
  out by email or web push.
- Hosting starts on a free tier. Scheduled jobs can run from GitHub Actions until notifications
  need an always-on service.
- Adding `web/` means adding JavaScript jobs to CI and an npm entry to Dependabot.

Built so far, on 2026-12-11, in `src/sports_tools/api/` and `web/`, with `scripts/serve.sh`
to build and run it:

- The service answers the dashboard, one league's lineup and one league's waivers as JSON
  under `/api`. It calls the same functions as `start-sit` and `waivers`, which moved to
  `weekly.py` so the two share them, and it takes the reports' wording and notes from the
  engine, so the pages and the command line cannot drift apart.
- The front end has the all-leagues dashboard, the league page with its lineup and waivers,
  and a read-only settings page. It is a PWA in form: a manifest, icons drawn for this
  project and a service worker that keeps the pages but never an answer from `/api`.
- At first it ran on the owner's computer only. The service has no login, so it listens on
  `127.0.0.1` unless told otherwise, refuses requests for any other host name, and warns
  when it is opened to a network. The pages load nothing from outside the service.
- At this point the service only read Sleeper and nflverse and stored nothing of its own,
  so there was no database. The second part, below, added the betting pages and a SQLite
  file for the backtest's runs.
- CI lints, type-checks, tests, builds and audits the web app inside the two jobs the
  ruleset already requires, and Dependabot watches `web/package-lock.json`.

A second part followed on 2026-12-11:

- Screens for the commands that had none: promotions, smart bets, the bet log with its
  bankroll rules and year's record, and the backtest's results with the calibration chart.
  Each shows the report module's own lines, so a page says what the terminal says. The
  work behind `promos` and `smart-bets` moved to `betting.py`, and the backtest's to one
  function, so the command line and the service run the same code.
- Opening a page never spends credits of The Odds API. The pages show the prices last
  read, by the app or the command line, for up to 24 hours, with when they were read and
  each price's age. Only a button reads new ones, it says what the read costs first, and
  prices under 10 minutes old are reused. This is stricter than fetching when a page is
  opened, which Phase 5 describes, because a page is opened far more often than a command
  is run.
- A week picker on the leagues and league pages.
- Installing: the settings page says how, and offers a button where the browser does. A
  browser that makes such offers but has not made one is told apart, with the reason
  ([#69](https://github.com/JustinGOrefice/Sports-Tools/issues/69)).
  `serve` takes `--tls-cert` and `--tls-key`, because a phone installs an app only over
  https. The certificate is the owner's to provide; `scripts/phone-cert.sh` makes one, as
  README.md's "On a phone" describes
  ([#73](https://github.com/JustinGOrefice/Sports-Tools/issues/73)).
- SQLite, for the one thing the app stores: backtest runs, kept in the user data
  directory, outside the repository, so the Backtest page can show the last one. The
  `backtest` command keeps its runs there too.
- The service has three requests that do something: two read prices and one runs the
  backtest. Each answers only a POST carrying a header that another website cannot send.
- With no login, the betting pages are off whenever the service listens beyond the
  owner's computer, unless `--betting-on-network` is passed.

A notice followed on 2026-12-11, which
[#11](https://github.com/JustinGOrefice/Sports-Tools/issues/11) asks for before this phase:
under every page the app says that this is a personal project, that it is not affiliated
with Sleeper, FanDuel, DraftKings, the NFL or nflverse, that nothing in it is betting
advice, that sports betting is for people aged 21 and over, and where to call for help.
The README has carried the same notice since Phase 0. The words are the service's, at
`/api/notice`, so the front end makes none up, and a test holds them to the README's. The
app asks for them once, when it opens, and shows no notice of its own if the service does
not answer.

A Matchup tab followed on 2026-12-11, beside the league page's Lineup and Waivers tabs. The
service answers `/api/leagues/{league_id}/matchup` from the same function as `matchups`,
and the report module gives it the headline, the notes and each starter's label, so the
tab and the terminal say the same. The tab shows the chance to win as set and with the
changes, the changes themselves, the riskier or steadier choice, and both teams' starters
with their points, spreads and labels. It takes the week picker's week, and a league
skipped by the command shows the command's reason. It was drawn in a headless browser at a
phone's width against the owner's leagues: a league with a matchup and a league in which
the owner has no players, which showed that reason once. No result of that run is recorded
here. In a playoff round over two weeks it shows the chance to win the round, with the
other week's score, from 2026-12-12
([#76](https://github.com/JustinGOrefice/Sports-Tools/issues/76)).

An Exposure page followed on 2026-12-11, beside the leagues in the main links. It shows
what `sports-tools exposure` prints, from `/api/exposure`, with the report module's own
lines as an outline, and takes the week picker's week. It reads the bet log, so when the
betting pages are off it leaves the bets out and says so.

An Alerts page followed on 2026-12-11, beside the leagues in the main links. It shows what
`sports-tools alerts` prints, from `/api/alerts`: each league's alerts with the bench
players who could take the slot, or the command's reason for a league it skips, with the
report module's heading and notes. A slot that will not score is marked apart from a
questionable starter, and each league's name leads to its lineup. The overview counts
each league's alerts, so the leagues page shows them beside the start/sit summary. Both
take the week picker's week. It was run against the owner's leagues on the Friday of week
14, for that week and the next: neither had an alert, and the page said so in the
command's words, with the command's reason for a team without players. The alerts were
drawn at a phone's width over the made-up league, and that showed a fault on the leagues
page, fixed the same day: each league's card had a tall gap under its name, from a style
meant for a name beside a slot. No result of that run is recorded here.

A Playoffs tab followed on 2026-12-11, beside the league page's other three. The service
answers `/api/leagues/{league_id}/playoffs` from the same function as `playoffs`, and the
report module gives it the headline, the table's rows, the cautions and the notes, so the
tab and the terminal say the same. The tab shows the chance to win the title and the next
match on the way, and each team that can still win it in a table with its chance to reach
the final and to win it. It has no week picker, because the command has no `--week`: it
always looks ahead from the week it is now. A week chosen on another tab stays in the
address, so going back to that tab keeps it. A league skipped by the command shows the
command's reason. It was run against the owner's leagues on the Friday of week 14, and
each league's answer matched the command's lines word for word. It was drawn at a phone's
width for a league in a first round of two weeks and for one whose bracket left the
owner's team out. No result of that run is recorded here.

The tab gained the chance to make the playoffs the same day, above the chance to win the
title, with a table of every team's record, points and chances. It was drawn at a phone's
width for the owner's league in its last regular-season week, which showed the table a
column wider than the screen; its gaps were narrowed the same day so that every column
fits. No result of that run is recorded here.

A Review page followed on 2026-12-12, in the main links, for the first part of
[#74](https://github.com/JustinGOrefice/Sports-Tools/issues/74). It shows what
`sports-tools review` prints, from `/api/review`: in each league, the season in a few
sentences, the table week by week and what the tool's lineup and the best one would have
changed, with the report module's own lines, the reason for a league it skips and the
note that one season is too few calls to judge the percentages by. It reviews the latest
season the owner has leagues in, every finished week of it, and offers the other seasons
and each finished week alone. A week that is over on the weekly pages, which only named the
command until then, links to that week's review, and a season that is over to the whole
season's. It was run against the owner's leagues the same day: the answers for the latest
season, for 2025 and for one week alone matched the command's lines word for word. Drawn at
a phone's width, the table week by week was wider than the screen; its gaps were narrowed
so that only the result needs a scroll. No result of that run is recorded here.

The second part followed the same day: Draft, Trades and Waivers tabs beside Lineups, from
`/api/review/draft`, `/api/review/trades` and `/api/review/waivers`. Each shows what its
command prints: a card for each draft, trade or waiver move with its sentences and tables,
and the league's summary, the keeper note and the notes. The report modules now build each
table row from its cells, and the command's text from the same cells, so the tabs and the
terminal cannot drift apart. A season picked stays as the tabs change. They were run against
the owner's leagues of 2025 and 2026: every line and row of each answer is in the command's
output, and every line of the output is on the page. Drawn at a phone's width, the draft's
and the moves' tables showed a sentence wrapped a word to a line; that column was widened,
so the table scrolls sideways to it instead. No result of that run is recorded here.

The HTML report that [#74](https://github.com/JustinGOrefice/Sports-Tools/issues/74) asked
for "if it costs little more" followed the same day: `sports-tools review --html FILE`, and
the same for `review draft`, `review trades` and `review waivers`, writes the review as one
page laid out as the Review page is. The draft's, trades' and moves' sections and tables
moved from the service to `review/layout.py`, and the reading of indented lines as an
outline to `outline.py`, so the web app and the HTML pages are built from the same parts.
The four pages were written for the owner's leagues of 2026: each line the command printed
is a line of its page, and each table row a row. At a phone's width the draft's player and
the sentence in a table's last column wrapped a word to a line, so both were given a
minimum width. No result of that run is recorded here.

Left out so far: a login ([#68](https://github.com/JustinGOrefice/Sports-Tools/issues/68)),
which the service needs whenever it listens beyond the owner's computer, as it does for the
phone; hosting and a deployed copy, which wait for the owner's choice of host; settings
that can be changed in the app, which would let a service with no login rewrite `.env`, so
they wait for the login; adding, settling and closing bets in the app, and the promotions
form of Phase 5, which are the app's first writes to the owner's money records and wait for
the same; the bet log and the promotions in SQLite, which stay in their files while the
command line writes them; and scheduled jobs, the weekly digest and the pre-kickoff alert
([#6](https://github.com/JustinGOrefice/Sports-Tools/issues/6)).

On 2026-12-11 the service was built and run against the owner's leagues, the example
promotions, his bet log and his bankroll rules. Every path under `/api` answered, and each
answer said what the command line had just printed: the lineup's changes with their
coin-flip marks, the note for the team that is out of its league in place of waiver
targets, the promotions with their warnings from the prices last read, the smart bets, the
bet log, the bankroll and the last backtest run. Opening the pages cost no credits. The
built app carries the notice. No answer of that run is recorded here.

That run asked the service for its answers and did not draw the pages.

The owner looked through the app in Chrome on a computer on the evening of 2026-12-11.
"Refresh from Sleeper", "Read prices" and "Run the backtest" worked, and the app installed
from the address bar. One fault showed, fixed the same day: a week picked from before this
one showed today's lineup in that week's games, all over, with changes to make to it,
because each lineup is read as it is set now. The week picker now lists this week and the
later ones. The service and the six weekly commands refuse an earlier week, and an earlier
season, and point to `review`, which grades the lineups that were set.

The Settings page's own install button did not show that evening, though Chrome offered the
install from the address bar ([#69](https://github.com/JustinGOrefice/Sports-Tools/issues/69)).
What held it back that evening was not pinned down. Chrome's rule that held a page's offer
back until the page had been clicked and viewed for 30 seconds, which web.dev still lists,
left Chromium in December 2024, and a fresh profile of Chrome 159 sends the offer within a
second of opening any page of the app. Chrome makes no offer on a device where the app is
installed already, so the page now says so when a browser that makes offers has not, and its
steps name the install entry in Chrome's and Edge's menus. Tried again after midnight, on
2026-12-12, in the same Chrome: the button showed, and installing from it worked.

A command the engine names between backticks, as in the note on a week that is over, showed
its backticks as text in the web app and on the pages that `start-sit --html` and
`waivers --html` write. Since 2026-12-12 both show it as code, without the backticks, and the words
stay the engine's ([#70](https://github.com/JustinGOrefice/Sports-Tools/issues/70),
[#88](https://github.com/JustinGOrefice/Sports-Tools/issues/88)). The review's HTML pages,
which followed, show it the same way.

The owner installed it on an Android phone over https on the night of 2026-12-11, with the
steps that README.md now gives under "On a phone". A certificate authority whose name
constraints named only the computer's address had its key deleted once the service's
certificate was signed, and Windows passed the port on to WSL. Chrome showed the page as not
secure until it was allowed to find nearby devices. The app then installed, opened in a
window of its own, and showed the Leagues, Alerts and Smart bets pages at the phone's width.

The review of the steps found that a constraint binds only the kinds of name it lists: one
on addresses alone leaves every site name open, and Chrome trusted a certificate for
`localhost` from such an authority. `scripts/phone-cert.sh` therefore also allows, of names,
only the reserved `invalid`. With that, Chrome refused the `localhost` certificate and
still trusted the address. The authority on the owner's phone predates that. It can sign
nothing, because its key was shredded, and the next certificate, due by December 2027,
comes from the script.

Still to do: a league's own page on a phone, and an iPhone.

### Phase 5: Odds and promotion maximizer

- An odds client for the chosen provider. To stay inside a free quota, odds are fetched on
  demand, when a promotion or a bet list is opened, and then cached. Every price shows its age.
  The client asks only for the markets a promotion needs and names the books it wants,
  because The Odds API charges for each market and each region.
- An odds maths library: price conversion, removing the bookmaker's margin to get a fair
  price, expected value, hedge and arbitrage calculators and Kelly staking. This is pure
  arithmetic and suits the template's strict typing and coverage floor.
- Promotions are entered through a short form with type, terms, limits and expiry.
- For each promotion the optimizer picks the best current market and reports the expected
  value, with an optional hedge at the other book.

| Promotion | How it is valued |
|-----------|------------------|
| Bonus bet (stake not returned) | Share of face value converted to cash; highest on longer odds, and fixed in advance when hedged at the other book |
| Profit boost | Expected value against the fair price, with the largest stake worth using |
| No-sweat or second-chance bet | Normal expected value plus the refund's value times the chance of losing |
| Deposit match with playthrough | Bonus amount minus the expected cost of the required wagering |
| Bet-and-get | Bonus value minus the expected loss on the qualifying bet |
| Parlay boosts and insurance | Estimated margin on the parlay against the size of the boost; often not worth using |

Having accounts at both books is what makes hedging possible. Sportsbooks can limit accounts
that only ever play promotions, so the tool shows the unhedged option as well. The owner read
both books' Pennsylvania terms on 2026-12-10, which the legal rules required before hedge
suggestions were built. Each promotion's own terms still apply to it.

Built so far, on 2026-12-10, in `src/sports_tools/odds/`:

- The odds maths: American and decimal prices, a market's margin, fair chances and prices
  with the margin removed, expected value, hedges, arbitrage and Kelly staking. The margin
  is removed either by scaling every implied chance alike or by the power method, which
  takes more of it from the longer prices. Expected value and hedges also cover a bonus
  bet, whose stake is not returned.
- A client for The Odds API behind an `OddsSource` interface, so the provider can be
  swapped. It lists events, reads the featured markets for every game, and reads any
  market, player props included, one game at a time. It names the markets and the books
  in every call and gives the most a call can cost. Answers are cached for ten minutes,
  each market carries the time the book last showed its prices, and the credits the API
  reports are kept between runs. A used-up quota and a rejected key are reported as such
  and never retried.
- The API key is read from `ODDS_API_KEY` in `.env` and sent in the `x-api-key` header,
  which the usage guide documents, so it stays out of URLs, the cache, logs and errors.
- The Odds API's terms, last updated 2026-08-31, were read again and say what "Phase 0
  findings" records: storing and showing the data is allowed, reselling it as a data
  product is not, and the key must be kept private.

The owner has created a key. On 2026-12-11 the tests behind the `integration` marker
passed against the real API: listing events cost nothing, and one market at one book cost
one credit, read from the header the usage guide documents. The error format has still
not been seen from the real API. The free plan does return player props: on 2026-12-11
one game's player points and its alternate lines were read, for two credits, and six of
the ten books answered. Five of them gave the alternate lines, which are one-sided: an
over at each line and no under.

Built on 2026-12-10 in `src/sports_tools/promos/`, with `sports-tools promos` to show it:

- Promotions are entered in `promos.toml`, which git ignores, in place of a form. The
  form waits for the web app's login, as Phase 4 records. `promos.example.toml` shows
  every kind with made-up offers.
- Each kind in the table above is valued, with parlay boosts and parlay insurance as two
  kinds. The fair chance of a bet is the consensus of up to ten books in one region,
  which costs the same credits as two, with each book's margin removed by the power
  method.
- For each active promotion the optimizer picks the play with the highest expected value
  and, for single bets, the play with the most profit locked in by a hedge at the
  owner's other book.

Left out so far: same-game parlays
([#52](https://github.com/JustinGOrefice/Sports-Tools/issues/52)), and player props apart
from the one a boosted price names since 2026-12-11, below; the search for the best prop
under a profit boost is [#49](https://github.com/JustinGOrefice/Sports-Tools/issues/49).
Another sport is read when a promotion names one. A bonus bet won from a promotion counts
at 70% of face value unless the promotion says otherwise, which is an assumption to replace
with the owner's own results
([#83](https://github.com/JustinGOrefice/Sports-Tools/issues/83)).

The owner ran `promos` against real prices on 2026-12-11, with the example promotions and
not yet his own. The three featured markets cost three credits, as `credit_cost` works
out. The sums were checked on that run: each expected value, parlay price and hedge
follows from the prices and the fair chances printed beside it. No price from it is
recorded here. It showed one fault, fixed the same day, and two things the owner decided
on that day:

- An expiry in a later year printed without its year, so it read as a date a few weeks
  off. A time in another year than the current one now carries its year, in the
  promotions and in the bet log, which runs over more than one year.
- The fair chance behind a play can rest on two or three books, the owner's two among
  them, for a game more than a week away that few books have priced. The smart bets
  need four books, and the promotions take any number and print it. The owner decided to
  keep such a play and warn about it: a leg that fewer than four books price now says
  that its fair chance is a rough estimate. The figure is `TRUSTED_BOOKS` in
  `odds/consensus.py`, and the smart bets' minimum reads the same one.
- A hedge was not held to the bankroll rules, so it could be many times the amount it
  locks in, and neither was a promotion's own stake. The smart bets' stakes are held to
  them. The owner decided to warn and not to cut: with a rules file, a stake or a hedge
  of the owner's own money that is over the rules is marked with the rule that binds,
  whether the maximum stake, the budget or the loss limit, as `bets add` words it. A
  hedge is checked with the first bet counted as placed, when that bet's stake is the
  owner's own money, so two bets that each fit the budget alone are still marked when
  together they do not. A smaller hedge would not lock the profit in, so nothing is cut
  down. A bonus bet's stake
  is not the owner's money and a deposit match's wagering is spread over many bets, so
  neither is held against a rule. A rules file or a bet log that cannot be read now stops
  `promos`, as it stops `smart-bets`.

It was run again on 2026-12-11 with the three decisions built and the owner's bankroll
rules set, still with the example promotions. The year showed on the expiries in 2030. A
leg that two or three books priced carried its warning, and one that seven priced did not.
A stake and a hedge over the rules were each marked with the rule that binds, a bonus
bet's stake and a deposit match were not, and a hedge was held to what the budget left
once the first bet was counted. The read cost three credits again.

The owner's first real promotions were entered on 2026-12-11, from the terms he read in
his own accounts: two tokens for a boost on a parlay, one for any fight in boxing or mixed
martial arts on two named days, and one for any soccer match over three. Neither could be
entered as the terms read, so two settings were built that day:

- `kickoff_from` and `kickoff_to` keep a promotion to the games that kick off between
  them. `expires` only says when the bet has to be placed by, and the free list of events
  showed as many fights after the two days as on them, any of which the best parlay could
  have taken a leg from.
- `sport` takes a list, for a promotion that covers more than one. Each sport is read
  apart, at a credit for each market, and a parlay can take its legs from any of them.

Both tokens were then priced against real prices: two sports for the fights and five
leagues for the soccer, one market each, for seven credits. The soccer moneylines have
three sides, the draw among them, and the consensus and the parlay search took them as
they are. Each parlay's price, fair chance and expected value follow from its legs. No
price from that run is recorded here.

The same day's promotions showed what the tool could not value. The owner asked for an
issue for each, and for the first to be built:

- **A boosted price on one named outcome**
  ([#48](https://github.com/JustinGOrefice/Sports-Tools/issues/48)), built that day and described below.
- **A profit boost on any player prop**
  ([#49](https://github.com/JustinGOrefice/Sports-Tools/issues/49)). It needs a search over a slate's props, which costs a credit for each
  market in each game.
- **A fair chance for a line with one side**
  ([#50](https://github.com/JustinGOrefice/Sports-Tools/issues/50)), built that day and described below. Books show a player's alternate
  lines with the over alone, so there is no under to take the margin from, and a
  milestone bet is usually on one of them.
- **Futures** ([#51](https://github.com/JustinGOrefice/Sports-Tools/issues/51)). A profit boost on a futures bet, at both books. Only
  moneylines, spreads and totals are priced.
- **Same-game parlays** ([#52](https://github.com/JustinGOrefice/Sports-Tools/issues/52)). Every parlay token also covers them. Legs from
  one game move together, so their separate chances cannot price them, and no book's
  price for one is in the data.
- **A reward that is not a bonus bet** ([#53](https://github.com/JustinGOrefice/Sports-Tools/issues/53)). A bet-and-get that pays in a
  subscription.

The boosted price was built on 2026-12-11 as a kind of promotion, `boosted_price`:

- It is the one kind that does not look for its bet. The promotion names the game, the
  market by The Odds API's key, the side, the line and, for a prop, the player, and gives
  the boosted odds and the most that can be staked.
- Its game is found in the free list of the sport's games and read apart, at a credit for
  each market named. A team's name fits every game it has to play, so the game is the
  first of them, as `bets add --game` takes a team's name, and a kickoff window chooses
  a later one. No other game is read or priced. The promotion has to give the day of its
  game or its own expiry, and a game in play is still its game, so the bet does not pass
  to the team's next game: once its game has kicked off nothing is read, and the report
  says so. Two boosted prices on one game share one read.
- Part of a name can fit two players at one line, or both teams. Their prices are not
  one bet's, so nothing is valued and the report names the bets the name fits. The other kinds'
  reads of a whole sport are as they were, and a market one of them already brings for
  the sport is not read again for the game: what the one-game read adds is joined to the
  game, so that no book's line is counted twice in the consensus.
- The fair chance is the consensus of the books that price both sides of that line, in
  the market the most of them price in full. The bet is valued at the boosted price and
  the whole stake, and hedged with the other side at the owner's other book when that
  book prices it. The warnings of the other kinds apply: a fair chance from fewer than
  four books, and a stake or a hedge over the bankroll rules.
- It always shows what each book pays for the same bet without the boost. When no book
  prices both sides, it says so and gives the chance at which the boosted price breaks
  even beside the chances those prices imply, with the books' margins still in them.
  That was as far as it went until #50, which follows.
- The web app's Promotions page shows the same lines. It counts the one game's read in
  the cost it shows before prices are read, and until the list of games is kept it
  counts a boosted price as one game. A list of games holds no price, so its age is no
  longer counted in the age of the prices a page shows.

It was run against real prices that day, on two boosted prices for one game's player
points, for two credits. One was on a line a book priced on both sides and was valued,
with the warning that one book is a rough estimate. The other was on an alternate line
with the over alone, and got what the books pay and where it breaks even. A pick of
"over" had matched a team with those letters in its name in a test, so a side has to be
spelled out in full and only a team is named by a part of its name. No price from that
run is recorded here.

The owner's `promos.toml` holds his own promotions since 2026-12-11, and he ran `promos`
from it that day: three tokens for a boost on a parlay, in boxing and mixed martial arts,
in five soccer leagues and in the NFL, and a boosted price, for twelve credits. Each
parlay's price, fair chance and expected value followed from its legs. By then no book
priced both sides of the boosted price's line, where two had a few hours before, so it
got no fair chance. That is the case #50 is for.

The fair chance for a line with one side was built on 2026-12-11, in `odds/consensus.py`:

- A book that shows a line with one side counts by an estimate. `one_sided_chance` finds
  the nearest line the book prices in full for the same bet, in the same market or its
  alternate, and takes the same share of the margin out of the one price: with the power
  method the same exponent, which is what the consensus uses.
- A boosted price counts each book once: by its full line when it shows one in any
  market named, or else by the estimate, and not at all when it prices nothing in full
  for the player. `FairChance` says how many of its books were estimates, and the report
  says so with the figure below.
- Two ways were named in the issue. A distribution fitted to a book's ladder of prices
  was not built: the margin had to come out of the ladder first either way, and with
  that done the estimate needs no curve.
- It was checked with the code itself on real prices already kept, at no cost: one
  game's player points, where 21 lines had the over alone at one book and both sides at
  another. One book's estimate missed the other books' fair chance by 2.8 percentage
  points on average and ran 1.0 high. The books' estimates averaged missed by 2.6 and ran
  0.7 high, on 12 lines. Taking nothing out of the price missed by 4.3, all of it high.
  Taking the same proportion out, in place of the same exponent, missed by 2.4, which
  21 lines cannot tell from 2.8, so the consensus's own method was kept. Books that
  price both sides differ from their own consensus by 0.9. So the estimate is some three
  times rougher than a full line and a little kind to the over.
- A book prices its alternate at its main line's number as it prices the main line: the
  same price in 28 of 40 cases, and within a point of chance in the rest.

Left out so far: one game is a small sample, and all but one of the 21 lines were a point
from the book's main line. An estimate further out is less sure than the figure says, and
nothing limits how far out one is made. It should be measured again on more games and other
markets, which costs a credit for each market in each game
([#83](https://github.com/JustinGOrefice/Sports-Tools/issues/83)). The search for the best
prop under a profit boost ([#49](https://github.com/JustinGOrefice/Sports-Tools/issues/49))
still reads no props, and the smart bets still count a line only when books price both of
its sides.

### Phase 6: Smart bets and tracking

- The fair price for a market is the consensus across books with the margin removed. FanDuel
  and DraftKings prices that beat it are listed with their estimated edge.
- Stakes use a fraction of the Kelly amount, capped by the bankroll rules below.
- A bet log takes manual entries and CSV imports. It reports return on investment and
  closing-line value, which shows whether picks beat the market long before the win-loss
  record means anything. The closing price is fetched shortly before kickoff, because The
  Odds API offers historical odds on paid plans only.
- Bankroll rules are set once: a budget, a maximum stake and a loss limit. The tool does not
  suggest stakes beyond them, and it links to 1-800-GAMBLER.
- A year-end summary of winnings and losses supports federal and Pennsylvania tax records. It
  reports totals from a complete bet log and does not calculate tax owed.

Most posted lines have a negative expected value, and the edges this phase finds are small
estimates. Promotions are the more reliable source of value, which is why Phase 5 comes first.

Built on 2026-12-10 in `src/sports_tools/smart_bets/`, with `sports-tools smart-bets` to
show it:

- The fair chance is the consensus the promotions use, from `odds/consensus.py`: up to ten
  books, the owner's two among them, each with its margin removed by the power method. A
  line counts only when at least four books price it.
- Each outcome is listed once, at whichever of FanDuel and DraftKings pays more, when its
  edge is 1% or more. The list is largest edge first, every price shows its age, and an
  edge of 5% or more carries a warning, because it usually means a price is out of date.
- A stake is a quarter of the Kelly amount. It is held to a `StakeLimits` of plain
  figures: a budget, a maximum stake and, when there is a loss limit, the room left
  before it. `smart_bets/rules.py` takes them from the bankroll rules and the bet log
  when the owner has a rules file, and `--bankroll` and `--max-stake` can then only lower
  them. Without a rules file the command takes the two flags alone. Bets on one game
  share one maximum stake, and the stakes of a list never pass the budget or the room
  before the loss limit. When the rules allow no stake, the prices are listed without one.
- The output says that the edges are small estimates and names 1-800-GAMBLER.

Left out so far: player props and other markets that are read one game at a time, and
the chance of a push on a whole-number line
([#80](https://github.com/JustinGOrefice/Sports-Tools/issues/80)).

An open bet in the log once lowered the bankroll and the room before the loss limit, but
not the maximum stake on its own game, so the list could suggest a full stake on a game
the owner had already bet. Since 2026-12-12
([#71](https://github.com/JustinGOrefice/Sports-Tools/issues/71)) the owner's own money on
open bets counts toward each game's maximum stake, by the odds provider's id for the game,
which a bet logged with `--game` keeps. A bonus bet puts none of the owner's money on its
game, so it counts toward none, as it counts toward neither the bankroll nor the loss
limit. A bet logged in the owner's words with `--event` has no id and could be on any game:
the list names each such bet whose game is still to come in its sport, says that no game's
maximum stake counts it, and says that `--game` matches a bet to its game. Matching the
words to a game was the other choice, and it would guess. Without a rules file the bet log
is not read, so the open bets count only under the rules.

`smart-bets` was run against real prices on 2026-12-11, with the owner's bankroll rules
set. No price at either book beat the fair price by 1% or more, across the games listed,
which the report calls the usual result. It cost no credits, because the prices `promos`
had read a minute before were reused. So a stake sized by the rules has still only been
seen against synthetic prices: that waits for a day when a price does beat the fair one.

The bet log was built on 2026-12-10 in `src/sports_tools/bets/`, with `sports-tools bets`
to keep it:

- The log is `bets.csv`, which git ignores; `bets.example.csv` holds made-up bets. Bets are
  added one at a time or imported from a CSV file, and settled by hand. Nothing reads a
  sportsbook account.
- `bets close` reads the closing price at the owner's own book for open bets about to kick
  off, and the consensus fair chance at that moment. `bets report` gives the return on
  settled bets and how the prices taken compare with the close.
- The bankroll rules are a budget, a maximum stake and a loss limit for a week, a month or
  a year, in `bankroll.toml`, which git ignores. `bets/bankroll.py` works out where the
  bankroll stands from the log and cuts a stake down to what the rules allow. The output
  names 1-800-GAMBLER and the Gaming Control Board's help page.
- `bets summary` gives a year's winnings, losses and net, overall and by book. It
  calculates no tax.

The tax records the log supports were read on 2026-12-10, for the Phase 6 checks in
[#11](https://github.com/JustinGOrefice/Sports-Tools/issues/11). The IRS says all gambling
winnings are reportable and that losses can be deducted only by a taxpayer who itemizes,
keeps "an accurate diary or similar record" and does not claim more than the winnings;
Publication 529 adds that from 2026 the deduction is limited to 90% of losses, and that
the record should show the date and type of each wager, where it was made and the amount
won or lost, backed by statements from the establishment. Pennsylvania taxes a resident's
winnings from every source, lets the cost of wagers be deducted from winnings of the same
year, and asks for detailed records of those costs. The log holds each of those fields.
None of this is tax advice, and the books' own statements remain the supporting proof.

Left out so far: closing prices are read only when the owner runs the command, and props,
parlays and bets logged in the owner's own words get no closing price. A prop names its
player in the `player` column since 2026-12-11, which the provider's prop prices name him
by too, so a closing price for one could be read by the same match later
([#78](https://github.com/JustinGOrefice/Sports-Tools/issues/78)). A profit boost cannot be
recorded when a bet is logged, so the log's to-win leaves it out until the bet is settled
with `--payout` ([#72](https://github.com/JustinGOrefice/Sports-Tools/issues/72)).

The owner logged a first real bet on 2026-12-11 and set his bankroll rules the same day.
The bet was a player prop in a sport other than the NFL, found with the free game lookup
under `--sport`, which is the first use of the log outside the NFL. `bets list`, `bets report` and
`bets bankroll` read it, and the bankroll held the open stake back from the budget and
from the room before the loss limit. No figure from the log is recorded here. Two things
came of it:

- The first attempt left out `--sport`, and the lookup, which defaults to the NFL, said
  that no listed game had the team. The README's example was an NFL bet and did not say
  that another sport needs the option, or that a prop's pick should name the player. It
  says both now.
- With only a prop open, `bets report` still said to run `bets close` to read closing
  prices, which no bet in the log could be given. The report now says that when no open
  bet can have one, and what kind of bet can.

The owner settled that bet on the night of 2026-12-11. It had won with a profit boost,
so it was settled with `--payout` at what the book paid, and the report, the bankroll and
the year's record all took in the boosted win.

Still to do: read a closing price for a moneyline, a spread or a total.

### Phase 7: Model quality

- A backtest harness replays past seasons from nflverse data.
- Calibration charts and scores for the confidence figures are shown in the app.
- An in-house projection model blends usage (snaps, targets, carries), matchup, team totals
  implied by betting lines and player prop lines, and is kept only if it beats the Phase 2
  source in the backtest.

Built on 2026-12-10 in `src/sports_tools/backtest/`, with `sports-tools backtest` to show
it:

- The replay walks forward. Each finished week is projected from only the results before
  it, with the data cut to that season and the one before, which is what the weekly
  commands load. Only players who went on to play are graded.
- The start/sit calls come from the lineup code itself. Each week the best-projected
  players at each position are dealt into made-up leagues, `advise` runs on every team,
  and each call's confidence is graded against the points the two players scored. A tie
  counts as half right.
- The calls are grouped into bands by stated confidence, each with the share that was
  right, a margin that counts a week as one unit, and a verdict: in line, too confident,
  too cautious or too few weeks to say. Beside them are the Brier score, the log loss and
  the one multiplier on every spread that would have fitted the calls best.
- Calls between two players in the same game are scored apart from the rest. The link
  between two such players is also measured directly, from every two rostered players in
  one game who could meet in a call: the correlation between their misses, with a margin
  that counts a week as one unit, for teammates and for opponents too. The line says
  whether the link the calls use fits, and names the setting that would fit best. That
  is the test of the independence assumption that Phase 2 left open.
- The projections are scored by position: bias, typical miss, and how often a result fell
  inside one spread and two.
- The results print as text, and `--html` writes one page with a calibration chart that
  loads nothing from the internet. The library takes any projection source, so a new
  model can be scored beside the baseline.

Since 2026-12-11 the web app's Backtest page shows the last run with its calibration
chart and tables (Phase 4).

Left out so far: injuries and late scratches, because nflverse's results only list who
played ([#79](https://github.com/JustinGOrefice/Sports-Tools/issues/79)); and the owner's
real rosters. The in-house model is described at the end of this phase. Each replayed game
uses the betting line as it stood near kickoff, where the weekly commands see an earlier
one.

The owner ran it on 2026-12-10 over the 2025 and 2026 seasons. The calls fitted best with
every spread 6% wider, and the owner asked for that to be applied:

- `SPREAD_SCALE` in `src/sports_tools/projections/spread.py` is 1.06. Every spread is the
  typical past miss times that setting, so the +/- figures and the confidence in the
  weekly commands hold it.
- The backtest grades the spreads with the setting in them. Its best-fitting spread is
  measured against the applied one, and the same line names the setting that would fit
  best and the range around it. `SPREAD_SCALE` should move only when it falls outside
  that range on a run over many seasons.

In that run the calls between two players in the same game were right more often than
stated, by more than the margin, and the owner asked for them to be fixed. The cause was
looked for before any figure was fitted, on 2026-12-10, over the same two seasons:

- The gap came from the teams that run happened to deal. Same-game calls are few, and with
  other seeds, or with 60 leagues a week in place of 5, they came out in line.
- The misses of two players in one game had nothing in common: a link of 0.00, give or
  take 0.01, across about 17,000 pairs who could meet in one call. Teammates came out at
  -0.03 and opponents at +0.03, which moves no call by as much as half a point. A link
  near 0.3 would have been needed to explain the gap.
- So no call moved. `SAME_GAME_LINK` in `src/sports_tools/lineup/confidence.py` is the
  named setting for the link, and it is 0. The weekly commands and the backtest both use
  it for two players in the same game, and for no one else.
- The backtest now reports the measured link beside the same-game calls, and says when
  the link is not why those calls are outside their margin. The measured link is the
  figure to put in `SAME_GAME_LINK` after a later run.

The owner ran it again with 60 leagues a week. The setting that fitted best read 1.08
where 1.06 is in use, and the calls stated above 90% were right 84% of the time. The owner
asked for both to be fixed and whether the fit rests on a large enough sample. Both were
looked into on 2026-12-11 with the backtest's code, on nflverse's results for the 2016 to
2026 seasons under half-point scoring, before any figure was moved:

- The fit rests on weeks, not calls. The 2025 and 2026 seasons are 31 finished weeks, and
  more made-up leagues deal the same weeks again. On those weeks the setting that fits
  best lands between 1.04 and 1.10 as the teams dealt change, and anything from about 0.98
  to 1.17 fits about as well. So 1.06 against 1.08 is chance.
- Over all eleven seasons, 188 weeks, the setting that fits best is 1.07 with 20 leagues a
  week and 1.08 with 60, and 1.02 to 1.12 fit about as well. The nine seasons the setting
  was not fitted on give the same. Single seasons range from 0.99 to 1.26. So
  `SPREAD_SCALE` stays at 1.06: the sample supports no other figure.
- The calls stated above 90% are too confident over the eleven seasons too: stated 92%,
  right 88%, a gap of 4 points with a margin of 4. Those calls are few. With 20 leagues a
  week they come from about 230 starters, each counted once a week, over eleven seasons,
  and from about 60 over the last two, where the margin is 10 points.
- The cause is the projected gap, not the spread. In those calls the starter was projected
  16.2 points ahead and finished 13.8 ahead: he scored 2.3 points below his projection,
  and the other player 0.2 above his. In the calls stated at 80% to 90% the starter fell
  1.2 short. The misses are the right size for their spreads, and a curve with heavier
  tails or a finer grouping of the small projections left the bands where they were.
- So no setting moved. The projections of the best-projected players run high, and a
  wider spread only offsets that on average. That is a matter for the projection model
  in this phase, which should be scored on it.
- The backtest now gives the range of spreads that fit the weeks replayed about as well
  as the best one, and says when that range is wide because the weeks are few. A new line
  compares the projected gap of the calls stated at 80% or more with the gap the players
  finished with, and says when the gaps were projected too wide. The notes say that the
  figures rest on weeks, and that more seasons narrow a margin where more leagues hardly
  do.

The reports used to say that their figures had not been checked. At the owner's request
they now say what the backtest checks and what it does not, and they hold no results
from any run:

- `projections` and `start-sit` say that the figures are estimates and that
  `sports-tools backtest` checks them against past seasons, counting only players who
  went on to play, with each game's betting line as it stood near kickoff. `start-sit`
  adds that the leagues are made up and are not the owner's rosters.
- `waivers` says that the backtest checks the projections behind its figures, but not
  the waiver percentages or the bids.

The in-house model was built on 2026-12-11, in `src/sports_tools/projections/model.py`, as
a second source behind the interface the baseline uses:

- It projects a player's chances and what he does with each one separately. His usage is
  his share of his team's pass attempts, carries and targets, weighted towards his latest
  games, blended with his share of the offence's snaps, times the volume expected from
  his team. His completions, yards and touchdowns for each chance are pulled towards the
  average for his position, touchdowns hardest.
- Yards are scaled by what the opposing defence has allowed for each chance, and yards
  and touchdowns by the points the betting lines expect from his team, each by no more
  than 20%. The result is blended four parts to one with the baseline, which also
  supplies kickers and the statistics the model leaves alone.
- The data is nflverse's: the player statistics and schedules the baseline already reads,
  and its snap counts, which start in 2012 and are matched through nflverse's own table
  of players. Both are in the table of sources under "Phase 0 findings". No dependency
  was added.
- The baseline stays the default. `SPORTS_TOOLS_PROJECTIONS=model`, or `--source model` on
  `projections`, `start-sit`, `waivers`, `matchups`, `playoffs`, `exposure`, `review` and
  `backtest`, selects the model, and the start/sit report then says which source its
  projections came from.
- `sports-tools backtest --compare` replays the same weeks with both sources and scores
  them on the same players: typical miss, average miss and bias by position, and the
  points scored by the lineups each source picks from the same made-up rosters. Each
  margin is on the difference between the two, with a week as one unit. Its result line
  says the model beat the baseline only when its typical miss is smaller by more than the
  margin and its lineups do not score fewer points by more than theirs.

The weeks graded were held out. The model's settings were fitted on the 2013 to 2019
seasons under half-point scoring, and nothing was fitted or changed after the later
seasons were looked at. The comparison was then run once on the 2020 to 2026 seasons,
on 2026-12-11, with the repository's code on nflverse's public results. That run was made
outside the owner's PC, with stand-in ids in place of DynastyProcess's table, and uses
none of the owner's leagues:

- Across 120 finished weeks and 42,411 projections made by both sources, the typical miss
  for players either source projected for 5 points or more went from 6.55 points to 6.47:
  0.08 closer, with a margin of 0.02. The average miss went from 5.07 to 5.02.
- Every modelled position was closer by more than its margin: quarterbacks by 0.12,
  running backs by 0.08, receivers by 0.08 and tight ends by 0.10. Kickers are the
  baseline's, so they are the same.
- Lineups picked by the model scored 96.18 points against 95.51 for the baseline's, on
  7,200 made-up rosters: 0.67 more, with a margin of 0.28. The two picked different
  starters on 68% of the rosters. The best lineup there was, picked with the results in
  hand, scored 113.40.
- No points and a full point for each reception gave the same answer: 0.08 closer both
  ways, and lineups ahead by 0.92 and 0.78.
- On the seasons it was fitted on, the model was 0.10 closer, so the held-out seasons
  kept most of the gain.
- The gaps behind the confident calls held up. In the model's calls stated at 80% or
  more, the starter was projected 10.6 points ahead and finished 10.2 ahead, inside the
  margin of 0.7. The baseline's were projected 11.0 ahead and finished 9.5 ahead on the
  same weeks. That is the fault the earlier run left to this model.
- The model's calls came out a little too cautious with the spread setting fitted for
  the baseline: stated 61.4%, right 62.5%. The setting that fitted them best was 0.99,
  with 0.95 to 1.04 about as good, where `SPREAD_SCALE` is 1.06.
- The share of start/sit calls that were right did not rise: 62.5% of the model's calls
  against 62.7% of the baseline's, with Brier scores of 0.226 and 0.225. Each source is
  graded there on leagues dealt from its own rankings, so those are not the same calls.
  The gain shows in the projections and in the points the lineups scored.

So the model beat the Phase 2 source on the held-out seasons, by a margin that is real
and small: about one part in a hundred of the typical miss, and two thirds of a point a
lineup each week. Switching the default to it is the owner's decision. If it becomes the
default, `SPREAD_SCALE` should be fitted again for it, on many seasons.

Left out of the model:

- Player prop lines. The roadmap names them. The free plan returns them one game at a time,
  as Phase 5 found on 2026-12-11, but the backtest would need past prop lines, which are
  historical odds and on paid plans only. Reading them every day is also one of the points
  where "Decisions" moves the odds data off its free plan. Both are the owner's decision.
- Injuries. The model does not know who is out, so an absent teammate's chances are not
  handed to anyone. nflverse publishes injury reports, and using them is the next step that
  could matter ([#79](https://github.com/JustinGOrefice/Sports-Tools/issues/79)).
- Each replayed game uses the betting line as it stood near kickoff, as the baseline's
  replay does. The model leans on that line a little more than the baseline, so the
  earlier line the weekly commands see may give back some of the gain.

The owner ran `start-sit --source model` against his leagues on 2026-12-11, for a week
still to be played. It and the baseline differed on several starters. Which was right is
not known until the games are played, and one week would not settle it.

### Performance review

The owner asked on 2026-12-10 for a look back at his own decisions, which
[#33](https://github.com/JustinGOrefice/Sports-Tools/issues/33) tracks in four kinds:
start/sit, drafting, trades and waiver moves. The weekly commands advise on what comes
next, and this grades what was done. It is outside the numbered phases.

- Sleeper's documented API was checked first, on 2026-12-11. Its matchups call answers
  for past weeks with each team's starters, its whole roster and the points every player
  scored under the league's rules. It does not say who was on the reserve or taxi list.
- Grading with hindsight and grading the decision are kept apart. The best lineup there
  was says what was on the bench. The lineup the tool would have picked beforehand says
  what could have been known.

Built on 2026-12-11 in `src/sports_tools/review/`, with `sports-tools review` to show it,
for the first kind:

- Every finished week of a season is reviewed in each league: the lineup the owner set,
  the best lineup from the same players, and the lineup `start-sit` would have picked
  from the same lineup and bench. The tool's lineup comes from the lineup engine itself,
  with each week projected from only the results before it by the backtest's replay,
  under the league's own scoring and with the projection source in use.
- Where the owner and the tool started different players who both played, the points
  they scored settle the call. A season's calls are counted with how often each side was
  ahead, the probability the tool stated for its picks and how many it rated coin flips.
- A starter whose team played and who has no statistics for the week is sat, as the
  engine sits a player listed as out, and what his replacement scored is counted apart
  from the calls. The replay only knows afterwards that he did not play.
- A starter on a bye is sat as well, and counted on a line of his own, because the
  schedule says so before the week and the tool never starts a player on a bye. His team
  that week is the one he last played for. A team defence, and anyone else the
  statistics do not follow, is placed by the team Sleeper lists, as the weekly commands
  place him.
- The record is given as played, and with the tool's lineups and the best lineups
  against the same opponents' scores.
- A week of the league's playoffs without a game is left out, and so is a best-ball
  league. A regular-season week counts with or without an opponent. In a league that
  drops a team each week, Sleeper empties the roster of a team that is out and shows
  players for it again once the league is over, so nothing after a team's first empty
  week is reviewed.

Left out of the review of the lineups:

- The reserve and taxi lists of past weeks, which Sleeper does not give. Every player who
  was not starting counts as bench, so the best lineup can hold a player who could not
  have been started without a roster move.
- Injury reports as they stood before each game. A player who was on the field and
  recorded no statistics also counts as not having played.
- A margin on the calls. One season is a few dozen at most, and the output says that it
  is too few to judge the stated percentages by.

It was run against the owner's leagues of 2025 and 2026, on 2026-12-11. The sums were
checked there: each week's differences add up to the gap between the lineups, and no
lineup scored more than the best one. The 2025 run is what showed the weeks after an
elimination. No result of those runs is recorded here, because it is real league data.

Built on 2026-12-11 in the same package, with `sports-tools review draft` to show it, for
the second kind:

- Sleeper's documentation was read first. It documents the calls for a league's drafts
  and for a draft's picks, and each pick comes with the round, the pick's number, the
  roster, the user who made it and the player's position at the time. Both calls were
  added to the client.
- A pick is graded on what the player has scored in the season's finished weeks under
  the league's own rules. The points are worked out from nflverse's statistics, because
  Sleeper's matchups only hold the players a team had. A draft that ended after the
  season had begun is graded on the weeks that kicked off after its last pick only.
- Each pick is set against its going rate: the average of the players of the same
  position picked nearest to it, up to three before and three after. That says what the
  league got for the position at that point in the draft. The owner's picks are added up
  against their going rates, and he is placed among the teams that drafted.
- Each pick is also set against what was still on the board: the players of the same
  position picked later, or not drafted, who went on to score more. That is hindsight.
  A league can hold more than one draft, such as one for veterans and one for rookies,
  and a player one of them took does not count as left on the board of another.
- Traded picks are followed on the draft board. Sleeper leaves a traded pick in the
  column of the team it began with and gives the roster that made it, and its call for
  one draft says which roster each column began with. That was checked against the
  owner's leagues, where it marks exactly the picks Sleeper's own list of traded picks
  names. A pick counts for the team that made it. The picks the owner's team traded for
  are marked among its own, and the picks it traded away are listed with what the other
  team took with them, graded like any pick.
- Every finished snake or linear draft of a league is reviewed. A keeper is shown and
  not graded. In a dynasty league whose rosters carried over, only the players picked
  later and that year's undrafted rookies count as still on the board, because Sleeper
  does not say who was on the rosters then.

Left out of the review of the draft:

- The decision as it stood on draft day. Both measures are results, so an injury counts
  against a pick as much as a bad choice does. The tool gave no advice on the draft, and
  has no rating of players before a season, so it has no pick of its own to compare.
  The draft assistant in "Other features worth building" would supply one.
- Auction drafts, which are named and not graded.
- What a pick is worth beyond this season, in a keeper or dynasty league. That needs the
  player values of [#1](https://github.com/JustinGOrefice/Sports-Tools/issues/1).
- What a pick was traded for. The review of trades, below, sets the players and picks
  that changed hands against each other.
- Who was managing a team. A pick counts for the team it was made for, whoever entered
  it, so the picks of a manager the owner took over from count as the owner's.
- Team defences and individual defenders, which the statistics do not follow.

It was run against the owner's leagues on 2026-12-11: two snake drafts and a dynasty
league's rookie draft. No result of that run is recorded here either.

Built on 2026-12-11 in the same package, with `sports-tools review trades` to show it,
for the third kind:

- Sleeper's documentation was read first. Its transactions call answers for one week of
  a league with every trade, waiver claim and free-agent move: the type and status of
  each, the rosters in it, the players added and dropped with the roster each went to or
  left, the picks that changed hands with the roster each began with and the one that
  gave it up, and any waiver budget sent. The call was added to the client, and the
  review reads it for every week from the first to the last finished one, keeping only
  the completed trades the owner's roster was in.
- Each trade is graded two ways, and both are results. What each side got in its lineup
  is a player's points in the lineup of the team that got him, in the weeks after the
  trade, from Sleeper's matchups: points on the bench, or after he was traded on or
  dropped, gave that team nothing. What the players scored since, wherever they played,
  comes from nflverse's statistics under the league's rules, and is hindsight: what a
  team would have had if a player had stayed. A player released to make room counts
  among what that team gave up there.
- A week counts when its first game kicked off after the trade went through, which is
  the rule the draft review uses for a draft held in season, and the two now share it.
  A week of the playoffs without a game, and the weeks after a team was eliminated, count
  for nobody, by the same reading of Sleeper's matchups as the review of the lineups.
- A pick of this season's draft is followed to the player taken with it, through the
  draft board's columns as the draft review reads them, and he counts from the later of
  the trade and the draft. Any other pick is listed and not valued, because that needs
  the player values of [#1](https://github.com/JustinGOrefice/Sports-Tools/issues/1).
  Waiver budget that changed hands is listed too.
- A league's trades are added up by the lineup measure, with how many the owner came out
  ahead in, behind in and level in.

Left out of the review of the trades:

- The decision as it stood on the day. Both measures are results, and the tool gave no
  advice on the trade, so it has nothing of its own to compare. The trade analyzer in
  "Other features worth building" would supply one.
- A value for a pick that has not been used, and for a player beyond this season in a
  keeper or dynasty league.
- Team defences and individual defenders, which have no statistics here and so count
  only in the lineup.

It was run against the owner's leagues later the same day, with the review of the waiver
moves. What that showed is below.

Built on 2026-12-11 in the same package, with `sports-tools review waivers` to show it,
for the fourth kind:

- The same transactions call supplies the waiver claims and free-agent moves, complete and
  failed, with the players added and dropped, the bid in a league with a waiver budget,
  and Sleeper's note on a claim that did not go through. The reviews of the trades and
  the moves read the league's transactions through one shared function.
- A pickup is graded three ways, all results. His points in the owner's lineup in the
  weeks after the move, from Sleeper's matchups, by the same crediting as the trades. What
  he scored since wherever he played, from nflverse under the league's rules, beside what
  the player dropped for him scored. And who else was there: the free agents of his
  position that week who went on to score more, with the best of them named. Who was free
  is everyone not on a roster in that week's matchups, which show the rosters once the
  week's moves were made, so the players the move dropped count as free and the ones it
  added do not.
- A claim that failed is listed with its bid, the completed claim of the same week that
  took the player and its bid, Sleeper's note, and what the player scored since: what
  was missed. Its would-be drop is listed too.
- A league's moves are added up: the moves that went through, the players picked up and
  dropped, the budget spent, the failed claims, the lineup points from the pickups, what
  the pickups and the drops scored since, and how many pickups no free agent of the same
  position went on to outscore.
- Reading the matchups for the trades showed that a week Sleeper has no side for a team
  in was being read as the team's elimination. Only a side with no players marks that
  now, as the review of the lineups has always read it.

Left out of the review of the waiver moves:

- The tool's own call for a past week. The `waivers` command needs the projections over
  the weeks ahead, the roster as it stood and the injury reports of the time, and the
  backtest's replay does not keep those. So there is nothing of the tool's own to compare
  yet; the backtest's walk-forward projections could supply it later, as the issue notes.
- The reserve and taxi lists of past weeks, as for the lineups: a player on a roster that
  week counts as taken, wherever he sat.

The owner ran the reviews of the trades and the moves against his leagues of 2025 and 2026
on 2026-12-11. The trades' sums held. The moves showed three things, fixed the same day:
a claim that failed because the owner's other claim for the same player went through was
told that its "winning bid" was the owner's own, and a claim that failed for roster size
was told it was outbid by a lower bid, so a failed claim now says whose claim took the
player and for how much; and in a league that cuts a team each week, the weeks after the
owner's team was out still counted on the "since" measures and were named as graded, so
once Sleeper shows a team without players nothing later counts on any measure, for the
trades too, and the review says from which week. A second run showed a pickup with no week
on the roster in a week the team still had players: he had gone straight onto IR, and
Sleeper's list of a week's roster leaves out the reserve and taxi lists, as the review of
the lineups had found. The reports and the README now say that a week on IR counts as a
week off the roster. The same gap would have made another team's IR and taxi players free
agents of the week, so a player a later week lists on a roster, with no claim or free-agent
move putting him there, now counts as rostered in the weeks between. No result of those
runs is recorded here.

With this, each of the four kinds in
[#33](https://github.com/JustinGOrefice/Sports-Tools/issues/33) is built, and the last
item there, draft day against today, waits on the player values of #1.

The web app gained a Review page on 2026-12-12, with Lineups, Draft, Trades and Waivers
tabs, and `sports-tools review --html FILE` writes the same as one page; Phase 4 records
both ([#74](https://github.com/JustinGOrefice/Sports-Tools/issues/74)).

A further feature, asked for by the owner on 2026-12-11 and not built:

- **Draft day against today.** Each pick's worth on draft day set against its worth now.
  The going rate only counts the points already scored. This would say what a pick's
  place in the draft made the player worth then and what he is worth today, for the
  rest of this season and, in a keeper or dynasty league, beyond it, so the picks that
  have risen and the ones that have fallen stand out. It needs a value for each player
  today, which [#1](https://github.com/JustinGOrefice/Sports-Tools/issues/1) is to
  supply, and a value for each pick on draft day, which the draft order itself or a
  rating made before the season can give. It would also supply the decision as it stood
  on draft day, which the review leaves out now.

## Suggested order against the calendar

The first plan expected Phases 0 to 2 to be a tight target for this season, and left the
web app and the model to the offseason. A first version of every numbered phase was built
on 2026-12-10 and 2026-12-11, so the order now is mostly about running and checking what
is built:

- **Now to early January 2027.** The fantasy regular season is ending, and most leagues
  play their playoffs in Weeks 15 to 17. The weekly commands exist in time for them.
  `start-sit`, `waivers`, `alerts`, `matchups`, `playoffs` and `exposure` were run against
  the owner's leagues on 2026-12-11, and so was the web app, in Chrome on a computer and
  installed on an Android phone. Since 2026-12-12 the chance to win a matchup covers a
  playoff round of two weeks as a whole. What still helps this season is a look at the
  start/sit page and a league's own page on a phone, which Phases 2 and 4 list.
- **January and February 2027.** The NFL playoffs and the Super Bowl are a busy period for
  sportsbook promotions. The key for The Odds API exists. `promos` has been run against
  real prices with the example promotions and with the owner's own, as have `smart-bets`
  and the bet log, where a first bet was logged and settled on 2026-12-11. This is the time
  to read closing prices, which Phase 6 still lists, and to log enough bonus bets to
  replace the 70% assumption
  ([#83](https://github.com/JustinGOrefice/Sports-Tools/issues/83)).
- **March to July 2027.** The offseason work. Hosting and a login for the web app
  ([#68](https://github.com/JustinGOrefice/Sports-Tools/issues/68)), with the scheduled
  jobs and notifications that wait for them. The confidence settings under other scoring
  ([#31](https://github.com/JustinGOrefice/Sports-Tools/issues/31)). The player values of
  [#1](https://github.com/JustinGOrefice/Sports-Tools/issues/1), which the trade analyzer
  and "draft day against today" wait for. Week 1 of a season, which the baseline cannot
  project yet ([#75](https://github.com/JustinGOrefice/Sports-Tools/issues/75)). And the
  owner's decision on making the usage model the default.
- **August 2027.** Draft tools from the extras list.
- **September 2027.** The first full season on the complete tool.

## Other features worth building

These are tracked together in
[#10](https://github.com/JustinGOrefice/Sports-Tools/issues/10) until each is picked up. In
rough order of value for the effort:

1. **Lineup alerts.** A starter ruled out before kickoff, a player on bye or an empty slot.
   Built on 2026-12-11 in `src/sports_tools/lineup/alerts.py`, with `sports-tools alerts`
   to show it:
   - Each lineup is checked as it is set now, without projections: an empty slot, a
     starter on a bye or without an NFL team, a starter the lineup engine counts as ruled
     out, and a questionable starter as a warning. A starter whose game has kicked off is
     locked and is not checked, and neither is anything once the week's last game has
     kicked off.
   - Each alert names the bench players who could take the slot. Which to start is left
     to `start-sit`.
   - A best-ball league is skipped, and so is a team Sleeper lists no game for in the
     league's playoffs, by the reading of the matchups the performance review uses.
   - The injury statuses are as old as Sleeper's player list, which Sleeper asks to be
     fetched at most once a day. The client now says when it fetched the list, and the
     report shows it.

   Left out so far: a notification sent to a phone and a run on a timer, which wait for the
   scheduled jobs of Phase 4
   ([#6](https://github.com/JustinGOrefice/Sports-Tools/issues/6)), and an injury report
   fresher than Sleeper's daily list, which needs a documented source of its own
   ([#79](https://github.com/JustinGOrefice/Sports-Tools/issues/79)).

   The web app gained an Alerts page the same day, and a count of each league's alerts on
   its leagues page, which Phase 4 records.

   It was run against the owner's leagues on 2026-12-11. It flagged each questionable
   starter with the bench players who fit his slot and could still play, left out a
   bench player on injured reserve and one whose game had been played, skipped the team
   that is out of its league, and said that the injury statuses were most of a day old.
   No result of that run is recorded here.
2. **Matchup win probability and playoff odds.** Simulating the week and the rest of the season
   also shows when to prefer a safe player over a volatile one. The week's chance to win
   was built on 2026-12-11 in `src/sports_tools/lineup/matchup.py`, with
   `sports-tools matchups` to show it:

   - Each starter's score is treated as the start/sit calls treat it: normal around his
     projection, with its spread, and linked to a player in the same game on either team
     by `SAME_GAME_LINK`. A team's score is the sum of its starters', so the gap between
     the two is normal and the chance to win is the chance it is above zero. Under these
     assumptions the figure is exact, so nothing is simulated.
   - The chance is given for the lineup as set and, when `start-sit` would change it, for
     the recommended lineup. The opponent's lineup counts as Sleeper has it set for the
     week, and a slot of theirs that will not score as it stands is pointed out.
   - A starter whose game is over counts at his points in Sleeper. One whose game is on
     counts at his points so far and the share of his projection for the time left on the
     clock, taking a game to last three and a half hours and to score at an even rate,
     with the variance cut by the same share. That is rough, and the report says so.
   - A starter on a bye, without a team, ruled out or without a projection counts as 0.
     Team defences have no projection, on either team, so the report names them.
   - For each bench player, starting him in place of the starter `start-sit` would take
     out is checked, and a swap that raises the chance to win by half a percentage point
     or more (`MIN_GAIN`) is listed as a riskier or a steadier choice. With spreads that
     depend only on position and projection size, two players seldom differ enough in
     risk to make up for fewer points, so the list is usually empty.
   - A best-ball league is skipped, and so is a week without an opponent, as the review
     reads Sleeper's matchups. A league that also plays each team against the median
     says that game is left out.

   Left out so far: the game against the league's median, which needs every team's
   lineup projected; best-ball leagues; and any check of the figure against past seasons,
   because the backtest replays made-up leagues without opponents
   ([#76](https://github.com/JustinGOrefice/Sports-Tools/issues/76)).

   It was run against the owner's leagues on 2026-12-11, in a week whose Thursday game
   had been played. The sums held, players in that game counted at their points, and a
   league in which the owner has no players was skipped. Every swap a bench player
   offered lowered the chance to win, the best of them by under one percentage point, so
   none was listed. One fault showed and was fixed the same day: the opponent's table was titled
   with a possessive, which reads badly after a team name ending in "s". No result of
   that run is recorded here.

   The web app gained a Matchup tab on its league page the same day, which Phase 4
   records. It shows what the command prints, in the command's words.

   A playoff round over two weeks followed on 2026-12-12 (#76), because the owner's
   leagues play them:

   - When the league's `playoff_round_type` makes this week's round last two weeks, as the
     chance to win the title reads it, and Sleeper's matchups pair the same two teams in
     the round's other week, the chance to win is for the round. The other week's gap and
     its variance are added to this week's, the weeks independent, as the title chance adds
     them. A test holds the two to the same figure in each week of a final.
   - The other week counts at Sleeper's points once every game of it has been on for as
     long as a game lasts, as set with the points so far while they are on, and, before
     anyone has set a lineup for it, with the lineup the start/sit engine would set for
     each team, with today's injury statuses. The headline gives that week's score in the
     order the weeks are played, and after the first week says how far ahead or behind the
     second one starts.
   - The chance with the start/sit changes and the riskier or steadier choice are weighed
     over the round too, so a team far behind after the first week is shown the bench
     players who can swing high.
   - When Sleeper pairs other teams in the round's other week, the chance is for this week
     alone and the report says so. `exposure`, which needs this week alone, reads nothing
     for the other week.
   - The code the title chance shares counted any week before the one looked at at
     Sleeper's points. With `matchups --week` ahead of the current week, that week may
     still be on, so a week now counts at Sleeper's points only once its games are over,
     and as set until then. The title chance always looks from the current week, whose
     earlier weeks are over, so its figures do not change.

   The Matchup tab shows it with no change of its own, since it shows the command's lines.

   The chance to win the title followed the same day, in
   `src/sports_tools/lineup/playoffs.py`, with `sports-tools playoffs` to show it:

   - It follows each team through the winners bracket Sleeper documents at
     `/league/<league_id>/winners_bracket`. The games for third and fifth place come from
     losers, so the title game is found as the last match a team reaches by winning, which
     rests only on the fields the documentation describes.
   - A match goes to the team that scores more over its round, and a team's score in a
     week is normal as the chance to win a matchup has it. The weeks and the rounds are
     independent, so the chance to reach each match and win it is worked out exactly
     through the bracket. For one week it gives what `matchups` gives for the lineups as
     set, which a test holds it to.
   - This week counts as the lineups are set, with the points so far. A later week counts
     every team with the lineup the start/sit engine would set, yours included, with
     today's injury statuses. A week of a round already played counts at Sleeper's points.
   - A round lasts one week or two by the league's `playoff_round_type`, which Sleeper
     sends with the league's settings: 1 makes the final two weeks long and 2 every round.
     The documentation does not describe the settings, so this was read from the owner's
     leagues, where a league with the value 2 repeated its first round's games over two
     weeks.
   - With points still to be scored, a round's chance is kept off 0 and 1, so a figure
     shown as certain means the games are over.
   - Before the playoffs Sleeper fills the bracket from the standings as they are, and the
     report says the games still to play can change it.

   It was run against the owner's leagues on 2026-12-11, the Friday of week 14. A league
   whose first round of two weeks had begun was figured over both weeks, a league whose
   bracket left the owner's team out on the standings of the day said so, and a league in
   which the owner has no players was skipped. That league's week 14 alone gave the
   `matchups` figure to six places. No result of that run is recorded here.

   The web app gained a Playoffs tab on its league page the same day, which Phase 4
   records. It shows what the command prints, in the command's words.

   The chance to make the playoffs followed the same day, in
   `src/sports_tools/lineup/race.py`, and `sports-tools playoffs` and the Playoffs tab
   show it while the regular season has games left:

   - The standings are each roster's wins, losses, ties and points, as Sleeper documents
     them. Teams rank by record, then by points scored. Sleeper fills its bracket from the
     standings before the playoffs, so the bracket checks the ranking: when its teams, or
     those with a bye, are not the top of the standings so ranked, the chance is left out
     and the report says why.
   - The games still to play are the pairs in Sleeper's matchups for each week left, which
     Sleeper lists ahead of time. Each team's score in a week is normal as the chance to
     win a matchup has it, this week as set and a later week with the lineup the
     start/sit engine would set. Two teams that play each other have their scores linked
     through the players they share an NFL game with.
   - The points that break a tie leave no exact sum, so the rest of the season is played
     out 20,000 times, from a fixed seed. A team is shown at 0% or 100% only when its wins
     alone settle it, which is worked out from the wins each team has and can still add.
   - The standings hold a week's results once Sleeper has scored it, so the number of
     games they hold says whether this week is still to play. When the teams' counts
     differ, or match neither, the chance is left out.
   - A league that plays each team against the median counts that game too: a win for the
     top half of the week's scores. None of the owner's leagues plays one, so that has
     not been checked against Sleeper's standings. A league with divisions is left out,
     because how they seed the bracket is not documented.

   Sleeper sends a `playoff_seed_type` with the league's settings, which the
   documentation does not describe. The owner's leagues with 0 and with 1 both seeded
   their brackets by record and then points. On 2026-12-11 the owner confirmed in the
   Sleeper app that the league sending 1 re-seeds its bracket after each round; the
   others send 0. Re-seeding pairs the best seed left with the worst, which the path
   through the bracket as drawn does not follow. A bracket of two rounds, like the
   owner's league of four playoff teams, plays the same games either way, so its chance
   is given. In a re-seeding league with more rounds, the title chance is left out while
   it is open, with the reason, and the chance to make the playoffs is still given, since
   re-seeding does not change who makes them. A team that is out, and the winner of a
   final already played, are named as before.

   Left out so far: tiebreakers other than points and leagues with divisions
   ([#77](https://github.com/JustinGOrefice/Sports-Tools/issues/77)), and the title chance
   in a re-seeding league of more than two rounds
   ([#66](https://github.com/JustinGOrefice/Sports-Tools/issues/66)).

   It was run against the owner's leagues on 2026-12-11, the Friday of week 14, the last
   week of one league's regular season. The chances added up to the number of playoff
   places and of byes, the bracket Sleeper had filled matched the standings as ranked, the
   league already in its playoffs gave no chance to make them, and the league without
   playoffs was skipped as before. No result of that run is recorded here.

   The title chance before the playoffs took in those seedings the same day. Each run of
   the games left ends in a seeding of the playoff places, and the bracket's places are
   filled from it: Sleeper's bracket, filled from the standings as they are, gives each
   place its seed. The chance through each seeding is exact, as before, and counts by the
   share of the runs that end in it, so a team outside the bracket on today's standings
   has a title chance too. Each pair of teams' chance in a round is worked out once, so
   even the near 18,000 seedings of a made-up league eight weeks from the playoffs took
   about a quarter of a second. To fill the places safely, the bracket must also pair its
   teams as a bracket seeded in that order does: first-round seeds that add up alike, and
   byes that wait for the right winners. When it does not, the chance to make the
   playoffs is left out with the reason, and the title chance uses the bracket as it is.

   It was run against the owner's leagues the same day. In the league in its last
   regular-season week, the bracket passed that check, the title chances added up to one
   and the chances to reach the final to two, and the owner's team, outside the bracket on
   the day's standings, had a chance at the title for the first time. The web app's
   Playoffs tab showed the same lines. No result of that run is recorded here.
3. **Prop lines as projection input.** Player prop markets are a strong signal for the
   start/sit engine. The Phase 5 client reads them one game at a time, and since 2026-12-11
   the promotions read them for a boosted price on a prop, but no projection uses them yet:
   reading them every day is one of the points where "Decisions" moves the odds data off
   its free plan.
4. **Exposure view.** How much rides on one player or one game across every league and every
   open bet. Built on 2026-12-11 in `src/sports_tools/exposure/`, with
   `sports-tools exposure` to show it and an Exposure page in the web app:

   - Each game still to finish lists the starters in it for the owner and against him, in
     every league, with the points each still has to score under that league's scoring,
     and the open bets on it, with the owner's own money on them and what they would win.
     The players who start in more than one of the week's lineups, on either side, are
     listed with their leagues.
   - The points are those the chance to win counts, from the matchups as they stand, so a
     league that `matchups` skips is left out for the same reason. It reads them after
     the week's last kickoff too, so a Monday night game still counts while it is on. A
     starter who will not score as he stands, and a game that is over, ride on nothing.
   - A bet is tied to a game by the day of its kickoff and the teams its game names, by
     nickname, from a table of the NFL's teams in `src/sports_tools/odds/teams.py`: every
     team named must play in that one game. A bet that cannot be tied to one game still to
     finish, such as a parlay with legs in two games, is listed apart.
   - It shows where things ride and gives no advice on them: no hedge and no pick.

   Props followed on 2026-12-11. The bet log has a `player` column, which `bets add
   --player` fills and which a moneyline, a spread or a total refuses, and a prop's line
   names him. A prop counts on its player when he starts in one of the week's lineups in
   the bet's game, matched by his full name whatever its case, punctuation or suffix, and
   an NFL prop whose game is in the owner's words, naming no team, is tied to the game
   through him when it kicks off that day. A prop on another sport or on several games
   stays apart. A player in two places, lineups and props, is listed with his open
   bets.

   Left out so far: a prop on a player in none of the week's lineups, which counts on its
   game alone; a prop logged before the column, whose player is only in the owner's
   words; how far the chance to win moves with one player's score, which
   would weigh a player by more than his points; and a game a parlay spans, which is
   listed apart rather than counted on each of its games
   ([#81](https://github.com/JustinGOrefice/Sports-Tools/issues/81)).

   It was run against the owner's leagues and bet log on 2026-12-11, the Friday of week 14,
   on the command line and on the web page at a phone's width. The Thursday game, which
   was over, was left out, a player started against the owner in two leagues was listed,
   a bet on another sport was listed apart, and the league in which the owner has no
   players was left out. No result of that run is recorded here.
5. **Trade analyzer.** Rest-of-season value for both sides, set against each roster's needs.
   It builds on the player values in
   [#1](https://github.com/JustinGOrefice/Sports-Tools/issues/1).
6. **Draft assistant.** Sleeper's API exposes draft picks as they happen.
7. **Weekly brief in plain language.** A short written summary of each league's calls,
   generated with the Claude API.
8. **Daily fantasy lineup optimizer.** FanDuel and DraftKings are understood to offer salary
   downloads and lineup uploads as CSV files, which would be a sanctioned way to exchange data
   with them. Confirm that, and Pennsylvania's fantasy contest rules, before building.
9. **More platforms and sports.** ESPN and Yahoo leagues. The betting side already works for
   any sport the odds provider carries.

## Architecture

```
src/sports_tools/
  sleeper/       Sleeper API client, cached and rate-limited
  projections/   projection sources behind one interface; scoring under league rules
  lineup/        lineup optimizer, start/sit confidence, the alerts on a lineup as set,
                 the chance to win a matchup, and the chances to make the playoffs and
                 win the title
  waivers/       free-agent ranking, drop candidates, bid suggestions
  exposure/      what rides on each game across the leagues and the open bets
  review/        past lineups graded against the best there were and the tool's own,
                 the draft's picks against the going rate, the trades and the waiver moves,
                 and the HTML page of each
  odds/          odds provider client and odds maths
  promos/        promotion types and the optimizer for each
  smart_bets/    prices that beat the fair price, and the stake for each
  backtest/      past weeks replayed to grade the projections and the confidence
  bets/          bet log, bankroll rules, closing-line value
  api/           FastAPI service
  cli.py         the command line
  config.py      settings from the environment and `.env`
  weekly.py      one week's lineup, waiver, alert, matchup, playoff and exposure work,
                 shared by the CLI and the service
  betting.py     the promotions and smart bets work, shared the same way
  store.py       SQLite, for the backtest runs the web app shows
  outline.py     a report's indented lines read as an outline, for the web app and the
                 HTML pages
web/             React and TypeScript PWA
```

- The engine is a library of typed, tested functions. The CLI, the API and the web app are
  thin layers over it.
- Every outside data source sits behind an adapter, so a provider can be replaced.
- Tests never call a live service, apart from the few behind the `integration` marker,
  which run only when asked for.
- Responses are cached, because odds providers charge by request.

## Phase 0 findings

These come from the providers' own pages, read on 2026-12-10. Quotation marks show a page's
own words. Nothing here is legal advice.

### Sleeper

| Question | What Sleeper's API documentation says |
|----------|----------------------------------------|
| Who may use it | It is "a read-only HTTP API that is free to use for non-commercial purposes". Commercial use needs a licence from Sleeper |
| Login | None: "No API Token is necessary, as you cannot modify contents via this API" |
| Rate limit | "A general rule is to stay under 1000 API calls per minute, otherwise, you risk being IP-blocked." The first draft's figure was right |
| Player list | The call is "intended only to be used once per day at most". The response is about 5 MB and is meant to be stored |
| Attribution | Asked for only where the trending data is used |
| Projections | Not documented |

Sleeper's General Terms of Use, last updated 2026-11-17, are stricter than the documentation
and do not mention the API. They prohibit crawling or scraping the Services, and getting data
from them "through any automated means, bot, script, spider, robot", in both cases "without
the express written consent of Sleeper". They define the Services as Sleeper's mobile apps
and website.

This roadmap reads the published documentation as Sleeper's written permission for the
documented endpoints, used non-commercially and within the limits above. Neither page says
this outright, and only Sleeper can settle it. The owner accepted the reading on 2026-12-10.
Two rules follow from it:

- Only documented endpoints are called. The projections endpoint is not documented and
  nothing grants permission for it, so it is ruled out unless Sleeper consents in writing.
- No Sleeper login, token or session is ever used, because the Terms prohibit giving account
  access to a third-party tool.

### Projection sources

No source found is free, documented and at the statistic level all at once.

| Source | Free | Documented | Weekly projections at the statistic level | Terms |
|--------|------|------------|-------------------------------------------|-------|
| nflverse player statistics, snap counts, schedules and injuries, through `nflreadpy` | Yes | Yes | No. These are results, not projections | CC BY 4.0, which asks for attribution |
| nflverse `load_ff_rankings` (FantasyPros consensus rankings) | Yes | Partly | No. A rank and one points figure whose scoring is not documented | Unclear. The data is collected from FantasyPros, whose site terms allow "a single copy made for personal use only" |
| nflverse `load_ff_opportunity` | Yes | Yes | No. Expected points for games already played | CC BY-SA 4.0 |
| Sleeper's projections endpoint | Yes | No | Yes | Ruled out above |
| FantasyPros API | A free key is described as returning sample data for "non-production use". Live data appears to need a membership at $8.99 a month | Yes, but the documentation pages could not be opened | Yes, according to its marketing page | Personal, non-commercial use. One call a second and 100 a day. It also forbids building "a service or product that competes with any service or product of FantasyPros" |
| ESPN's fantasy API | Yes | No | Not checked | Ruled out as undocumented |
| `ffanalytics` | Yes | Yes | Yes, by scraping other sites | Ruled out, because it scrapes |
| MySportsFeeds, Fantasy Nerds, SportsDataIO | No | Yes | Yes | From $5 a month plus an add-on, $499 a year, and a trial with scrambled data |

The first draft's starting point, the nflverse rankings data, is not at the statistic level
and its licence is unclear, so it is not used.

The recommendation is to build a baseline projection in Phase 2 from nflverse results: recent
per-game statistics weighted towards the latest weeks, adjusted for snap share, injuries and
the team totals implied by the betting lines in the nflverse schedule data. It is the only
route that is free, documented and openly licensed. It will be weaker than a professional
projection when a player's role changes, and it makes Phase 2 larger. The FantasyPros API is
the backup if the owner accepts the cost and the clause on competing products.

`nflreadpy` 0.1.5 installs and imports on Python 3.15.2 on Windows, with polars 2.2.0. That
was tested in a throwaway environment. It became a dependency in Phase 2.

Phase 2 added one more source. nflverse identifies players by their NFL id and Sleeper by
its own, and Sleeper's player list carries the NFL id for only a small share of players.
The link comes from DynastyProcess's player id table, which `nflreadpy` reads with
`load_ff_playerids`. Its repository is licensed GPL-3.0 and states no separate terms for
the data. That licence puts its conditions on passing a work on, and the table is only
downloaded and used on the owner's machine: it is never committed or redistributed.

### Odds providers

| Provider | Free quota | FanDuel and DraftKings | Other books for a consensus | Player props | Terms and limits |
|----------|------------|------------------------|-----------------------------|--------------|------------------|
| The Odds API | 500 credits a month | Yes | Seven more in its US region, and Pinnacle in its EU region | Yes, one event at a time. The free plan lists "All betting markets", and a key on it read one game's player points on 2026-12-11, as Phase 5 records | Storing the data "indefinitely" and showing it in an app are allowed. Reselling it as a data product is not |
| SportsGameOdds | 2,500 objects a month, ten requests a minute, prices up to ten minutes old | Yes | Yes, without Pinnacle | Yes | The free plan is "For testing, prototyping, and initial development", and stored data must be deleted when the account ends |
| TheRundown | 20,000 data points a day, up to 200,000 a month, prices five minutes old | Yes | BetMGM only | No | Free for "internal business or personal use". Its terms page could not be opened |
| OddsPapi | 250 requests a month | Not guaranteed on the free plan | Not stated | Paid plans only, as far as its page shows | No resale as a standalone product |
| odds-api.io, OpticOdds, SportsDataIO | No usable free tier | | | | New free keys paused, sales contact only, and scrambled trial data |

The recommendation is The Odds API, with SportsGameOdds as the backup. Its API host is
`api.the-odds-api.com`. The other books are used only as prices for the consensus. The tool
recommends bets only at FanDuel and DraftKings.

How The Odds API counts usage decides how the Phase 5 client is built:

- Listing sports and events is free.
- A call for moneylines, spreads and totals costs one credit for each market in each region,
  and one call returns every NFL game.
- An event's player props cost one credit for each market returned in each region.
- Naming up to ten books in place of a region counts as one region, which is how Pinnacle is
  added without paying for the EU region.
- Historical odds cost ten times as much and are on paid plans only.

Fetching the three main markets three times a week costs about 39 credits a month. Four prop
markets for five games a week costs about 88 more. Ten prop markets for those games, with a
second region for the main markets, brings the total to about 300.

### Sportsbook terms

The Pennsylvania sportsbook terms of FanDuel and DraftKings could not be opened by an
automated reader, because both sites refuse them. The owner read them in a browser on
2026-12-10 and found nothing in them against this plan:
[FanDuel's terms](https://account.pa.casino.fanduel.com/terms) and
[house rules](https://www.fanduel.com/fanduel-sportsbook-house-rules-pa), and
[DraftKings' terms](https://sportsbook.draftkings.com/legal/pa-terms-of-use). That meets the
condition for building hedge suggestions in Phase 5. This file records the owner's
conclusion and does not quote the Pennsylvania text.

What could be read comes from related documents, not the Pennsylvania text:

- `fanduel.com/terms`, which the first draft cited, is FanDuel's fantasy terms, updated
  2026-12-02. It prohibits using "any robot, spider, scraper, sniping software or other
  automated means to access the Service".
- FanDuel's sportsbook terms for Louisiana, dated 2026-03-30, require every bet to be placed
  through its own interfaces and prohibit bots, letting anyone else use the account and
  holding more than one account.
- The house rules that each book filed with the Massachusetts regulator prohibit betting as
  an agent or proxy for someone else. DraftKings' rules void "Syndicate Betting", defined as
  customers working together to place bets.
- None of these documents mentions hedging or arbitrage by name. FanDuel's house rules
  acknowledge "related or corresponding bets" on "the betting products of other third
  parties" and accept no liability when one side is voided.
- Both books keep wide discretion. FanDuel may exclude a customer from promotions "without
  any requirement to give reasons". Search results quote DraftKings' terms as prohibiting
  "Any type of bonus abuse", without a definition.

Nothing read contradicts the rules under "Legal and compliance". The terms of each promotion
were not reviewed, and they can add conditions of their own.

### Google Play

Google Play's gambling policy matters only if a native app is built. It does not ban an app
that gives information and takes no bets. It treats "sports score/odds/performance tracking"
as companion functionality, so such an app may not carry gambling advertisements, and it may
not have buttons, links or web views that send the user to place a bet.

## Decisions

Settled by the owner on 2026-12-10:

| Decision | Choice |
|----------|--------|
| Audience | A personal tool for the owner |
| State | Pennsylvania |
| Paid services | Free tiers first, upgrading later |
| Front end | React and TypeScript |
| How to read Sleeper's terms | Sleeper's documentation permits non-commercial use of the documented endpoints |
| Projection source | A baseline built from nflverse results in Phase 2. The FantasyPros API is the backup, if its cost and its clause on competing products are acceptable |
| Odds provider | The Odds API on its free plan of 500 credits a month, with SportsGameOdds as the backup. The owner has created the API key |

"Phase 0 findings" has the reasons for the last three.

Still open:

| Decision | Recommendation |
|----------|----------------|
| Web app or native apps | PWA first; wrap it for the stores later if needed |
| Hosting | Choose in Phase 4 |

When to move a service off its free tier:

| Service | Upgrade when |
|---------|--------------|
| Odds data | Prop lines are needed every day as projection input, the Phase 6 bet list needs fresher prices than on-demand fetching gives, or closing-line value needs historical odds |
| Projections | The baseline built from nflverse results proves too weak in the Phase 7 backtest, or its data breaks during a season |
| Hosting | Notifications need an always-on service |

## Risks

| Risk | Mitigation |
|------|------------|
| A law, a tax rule or a provider's terms change | Re-read them every year before the season, as [#11](https://github.com/JustinGOrefice/Sports-Tools/issues/11) tracks |
| A data source changes or disappears | Adapters, synthetic fixtures and a second source identified in Phase 0 |
| Sleeper treats its Terms of Use as covering the API | Call only documented endpoints, stay non-commercial and far below the rate limit, and stop if Sleeper objects |
| The baseline projection is weaker than a professional one | Measure them in the Phase 7 backtest, say in the reports what it checks and what it does not, and keep the FantasyPros API as the backup |
| A free odds quota is too small for a feature's refresh rate | Fetch on demand, cache, show each price's age, and upgrade at the points listed under "Decisions" |
| Confidence figures look precise but are miscalibrated | Measure their calibration in the Phase 7 backtest, say in each report what it checks and what it does not, and run it again as seasons are added |
| Sportsbooks limit accounts that mostly play promotions | Show unhedged options and leave the choice to the owner |
| Store review rejects or restricts the app | The PWA needs no review; treat native as optional |
| The fantasy season ends before the engine has been run on the owner's leagues | It was built in time for the 2026 playoffs. Failing that, check it against 2026 data in the offseason, as the backtest and the performance review already do, and target the 2027 draft |

## Sources

- [Sleeper API documentation](https://docs.sleeper.com/)
- [Sleeper General Terms of Use](https://support.sleeper.com/en/articles/5486620-general-terms-of-use)
- [Pennsylvania Gaming Control Board guidance on proxy wagering](https://gamingcontrolboard.pa.gov/sites/default/files/2026-09/PGCB%20Ltr%20to%20iGaming%20and%20Sports%20Wagering%20Holders-Operators%20RE%20Guidance%20on%20Monitoring%20Accounts%20for%20Proxy%20Wagering%20-%2010.3.2023.pdf)
- [58 Pa. Code § 1408a.4](https://regulations.justia.com/states/pennsylvania/title-58/part-vii/subpart-q/chapter-1408a/section-1408a-4)
- [Pennsylvania Department of Revenue on gambling and lottery winnings](https://www.pa.gov/agencies/revenue/forms-and-publications/pa-personal-income-tax-guide/gambling-and-lottery-winnings)
- [Kiplinger on the federal limit on gambling loss deductions](https://www.kiplinger.com/taxes/new-gambling-loss-deduction-limit)
- [IRS Topic 419, gambling income and losses](https://www.irs.gov/taxtopics/tc419) and
  [IRS Publication 529](https://www.irs.gov/pub/irs-pdf/p529.pdf), for the records a
  deduction of losses needs
- [Pennsylvania Gaming Control Board help for problem gambling](https://responsibleplay.pa.gov/get-gambling-addiction-help/)
- [DraftKings Sportsbook terms of use](https://sportsbook.draftkings.com/legal/us-terms-of-use)
  and its [Pennsylvania terms](https://sportsbook.draftkings.com/legal/pa-terms-of-use),
  which the owner read
- [DraftKings house rules filed in Massachusetts](https://massgaming.com/wp-content/uploads/DraftKings-House-Rules-8.18.25.pdf)
- [FanDuel fantasy terms of use](https://fanduel.com/terms)
- [FanDuel Sportsbook terms for Pennsylvania](https://account.pa.casino.fanduel.com/terms) and
  [house rules for Pennsylvania](https://www.fanduel.com/fanduel-sportsbook-house-rules-pa),
  which the owner read
- [FanDuel Sportsbook terms for Louisiana](https://d38ayms4az88sz.cloudfront.net/SB/LA/2026-03-30T12-57-08.html)
- [FanDuel house rules filed in Massachusetts](https://massgaming.com/wp-content/uploads/FanDuel-House-Rules-7.30.26.pdf)
- [Google Play policy on real-money gambling, games and contests](https://support.google.com/googleplay/android-developer/answer/9877032)
- [Apple App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/)
- [Apple developer forum report on gambling-related content](https://developer.apple.com/forums/thread/836211)
- [Legal Sports Report on Pennsylvania sports betting](https://www.legalsportsreport.com/sports-betting-states/pennsylvania/)
- [nflreadpy](https://pypi.org/project/nflreadpy/), the Python package for nflverse data,
  and the [nflverse data licence](https://github.com/nflverse/nflverse-data/blob/main/LICENSE.md)
- [DynastyProcess data](https://github.com/dynastyprocess/data), the source of the player id
  table, and its [licence](https://github.com/dynastyprocess/data/blob/master/LICENSE)
- [FantasyPros API terms of use](https://api.fantasypros.com/public/v2/terms-of-use),
  its [API overview](https://www.fantasypros.com/api-data/) and its
  [site terms](https://www.fantasypros.com/about/legal/)
- [ffopportunity](https://ffopportunity.ffverse.com/)
- [The Odds API](https://the-odds-api.com/), its
  [usage guide](https://the-odds-api.com/liveapi/guides/v4/),
  [bookmaker list](https://the-odds-api.com/sports-odds-data/bookmaker-apis.html),
  [market list](https://the-odds-api.com/sports-odds-data/betting-markets.html) and
  [terms](https://the-odds-api.com/terms-and-conditions.html), and a
  [third-party pricing comparison](https://oddspapi.io/blog/odds-api-pricing-2026-comparison/)
- [SportsGameOdds pricing](https://sportsgameodds.com/pricing),
  [TheRundown pricing](https://therundown.io/pricing) and [OddsPapi](https://oddspapi.io/)
