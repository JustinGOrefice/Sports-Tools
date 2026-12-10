# Roadmap

Sports Tools is a personal fantasy football and sports betting assistant. It reads the owner's
Sleeper leagues and recommends who to start, who to sit and who to pick up, each with a
confidence figure. It also works out the best use of FanDuel and DraftKings promotions and
finds bets priced better than the market. It runs as one web app that installs on a phone.

**Status:** initial scope, written 2026-12-10, with the owner's first decisions recorded the
same day. Nothing is built yet and the repository is still the unmodified project template.
Phase 0 starts with `scripts/init.sh`.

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

These points were checked through search results and Apple's guideline page. The Sleeper
documentation, the sportsbooks' full terms, the odds providers' own pages and Google Play's
gambling policy could not be opened from the environment this was written in, so Phase 0
re-checks them. Sources are listed at the end.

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
| Each promotion is used within its own terms, which are entered with it. Hedge suggestions stay off until both books' terms have been read | Hedging appears to be legal in regulated states, but a book's terms may restrict it |
| Data comes from documented sources, within their terms and licences, with attribution where asked. Undocumented endpoints are used only if the provider's terms allow it | Sleeper's terms of use, the odds provider's terms and the CC BY 4.0 licence on nflverse data |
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
  projection size.
- Phase 7 measures calibration against past seasons: of all the calls labelled 70%, about 70%
  should have been right. Until then the percentages are estimates that have not been checked.

## Phases

Sizes are rough, for part-time work: S is a few days, M is one to two weeks, L is several weeks.

| # | Phase | Size | Done when | Issue |
|---|-------|------|-----------|-------|
| 0 | Foundations and decisions | S | Template initialized, projection source and odds provider chosen, unchecked facts confirmed | [#2](https://github.com/JustinGOrefice/Sports-Tools/issues/2) |
| 1 | Sleeper connection | S | One command lists every league and current lineup for a username | [#3](https://github.com/JustinGOrefice/Sports-Tools/issues/3) |
| 2 | Start/sit engine | M | A weekly report per league gives the recommended lineup with a confidence for each call | [#4](https://github.com/JustinGOrefice/Sports-Tools/issues/4) |
| 3 | Waiver wire | S | Each league gets ranked pickups with a drop for each, or "no move this week" | [#5](https://github.com/JustinGOrefice/Sports-Tools/issues/5) |
| 4 | Web app | L | The same reports are usable from a phone browser and install to the home screen | [#6](https://github.com/JustinGOrefice/Sports-Tools/issues/6) |
| 5 | Odds and promotion maximizer | M | Each active promotion gets a recommended play and its expected value in dollars | [#7](https://github.com/JustinGOrefice/Sports-Tools/issues/7) |
| 6 | Smart bets and tracking | M | A list of bets priced better than fair value, with stakes, and a log that scores past bets | [#8](https://github.com/JustinGOrefice/Sports-Tools/issues/8) |
| 7 | Model quality | L | Confidence figures are calibrated against past seasons and the results are published in the app | [#9](https://github.com/JustinGOrefice/Sports-Tools/issues/9) |
| 8 | Extras | — | See "Other features worth building" | [#10](https://github.com/JustinGOrefice/Sports-Tools/issues/10) |

Phases 1 to 3 build on each other. Phases 5 and 6 depend only on Phase 0, so they can start
whenever betting is more useful than fantasy work.

### Phase 0: Foundations and decisions

- Run `scripts/init.sh sports-tools "<description>"`, commit, then set up the Claude review
  token and run `scripts/github-setup.sh` as the README describes.
- Confirm the facts that could not be checked: Sleeper's rate limit (reported as 1,000 calls a
  minute) and its attribution request for trending data, each odds provider's coverage of
  FanDuel, DraftKings and NFL player props, its free quota, and Google Play's policy.
- Start the legal checks in [#11](https://github.com/JustinGOrefice/Sports-Tools/issues/11)
  that gate Phase 1.
- Choose a free, documented projection source after comparing coverage, licence terms and
  stability.
- Choose an odds provider whose free tier covers FanDuel, DraftKings and enough other books
  to form a consensus price.
- Allow the data hosts in any restricted development or CI environment. `api.sleeper.app` was
  blocked in the environment this roadmap was written in, so no live call has been tested.

### Phase 1: Sleeper connection

- A typed client for users, leagues, rosters, matchups, league settings, the player list and
  trending players, with caching, retries and a rate limiter. The player list is large and is
  refreshed once a day.
- Models for each league's scoring settings and roster slots, since both differ by league.
- Tests run against synthetic responses in Sleeper's format, so no real league data is
  committed. Live calls sit behind the `integration` marker that `pyproject.toml` already
  defines.

### Phase 2: Start/sit engine

- Projection sources sit behind one interface so a source can be swapped without touching the
  rest. Projections must be at the statistic level (yards, catches, touchdowns), because points
  have to be recomputed under each league's scoring.
- A lineup optimizer fills every slot, including flex and superflex, to maximize expected
  points.
- Each decision reports the confidence defined above, plus the main reasons behind it.
- Injury status, bye weeks and players whose games have already started are respected.
- Output is a CLI command and a single HTML report, so it is readable on a phone before the
  web app exists.

### Phase 3: Waiver wire

- The free-agent pool for a league is every player minus the ones on its rosters.
- Ranking combines next-week and rest-of-season value, the owner's weakest positions, upcoming
  byes and Sleeper's trending adds.
- Each target is paired with the player to drop, and with a suggested bid where the league
  uses a waiver budget.
- "No move this week" is a normal result when nobody available clearly beats the bench.

### Phase 4: Web app

- A FastAPI service exposes the engine. A React and TypeScript front end in `web/` is built as
  a PWA.
- Screens: an all-leagues dashboard, a league page with lineup and waivers, and settings.
- Data starts in SQLite and moves to Postgres only if the tool gains more users.
- A login protects the deployed app, since it will hold the bet log and bankroll.
- Scheduled jobs refresh players and projections. A weekly digest and a pre-kickoff alert go
  out by email or web push.
- Hosting starts on a free tier. Scheduled jobs can run from GitHub Actions until alerts need
  an always-on service.
- Adding `web/` means adding JavaScript jobs to CI and an npm entry to Dependabot.

### Phase 5: Odds and promotion maximizer

- An odds client for the chosen provider. To stay inside a free quota, odds are fetched on
  demand, when a promotion or a bet list is opened, and then cached. Every price shows its age.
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
that only ever play promotions, so the tool shows the unhedged option as well. Hedge
suggestions stay off until both books' terms have been read, as the legal rules require.

### Phase 6: Smart bets and tracking

- The fair price for a market is the consensus across books with the margin removed. FanDuel
  and DraftKings prices that beat it are listed with their estimated edge.
- Stakes use a fraction of the Kelly amount, capped by the bankroll rules below.
- A bet log takes manual entries and CSV imports. It reports return on investment and
  closing-line value, which shows whether picks beat the market long before the win-loss
  record means anything.
- Bankroll rules are set once: a budget, a maximum stake and a loss limit. The tool does not
  suggest stakes beyond them, and it links to 1-800-GAMBLER.
- A year-end summary of winnings and losses supports federal and Pennsylvania tax records. It
  reports totals from a complete bet log and does not calculate tax owed.

Most posted lines have a negative expected value, and the edges this phase finds are small
estimates. Promotions are the more reliable source of value, which is why Phase 5 comes first.

### Phase 7: Model quality

- A backtest harness replays past seasons from nflverse data.
- Calibration charts and scores for the confidence figures are shown in the app.
- An in-house projection model blends usage (snaps, targets, carries), matchup, team totals
  implied by betting lines and player prop lines, and is kept only if it beats the Phase 2
  source in the backtest.

## Suggested order against the calendar

- **Now to early January 2027.** The fantasy regular season is ending, and most leagues play
  their playoffs in Weeks 15 to 17. Phases 0 to 2 are the only work that can help this season,
  and that is a tight target. Phase 3 can slip to the offseason without blocking anything.
- **January and February 2027.** The NFL playoffs and the Super Bowl are a busy period for
  sportsbook promotions, so Phases 5 and 6 are the most useful work, starting with the CLI.
- **March to July 2027.** Phase 4 and Phase 7. The offseason is the time to build the web app
  and test the model against the 2026 season.
- **August 2027.** Draft tools from the extras list.
- **September 2027.** The first full season on the complete tool.

## Other features worth building

These are tracked together in
[#10](https://github.com/JustinGOrefice/Sports-Tools/issues/10) until each is picked up. In
rough order of value for the effort:

1. **Lineup alerts.** A starter ruled out before kickoff, a player on bye or an empty slot.
2. **Matchup win probability and playoff odds.** Simulating the week and the rest of the season
   also shows when to prefer a safe player over a volatile one.
3. **Prop lines as projection input.** Player prop markets are a strong signal for the
   start/sit engine, and Phase 5 already fetches them.
4. **Exposure view.** How much rides on one player or one game across every league and every
   open bet.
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
  lineup/        lineup optimizer and start/sit confidence
  waivers/       free-agent ranking, drop candidates, bid suggestions
  odds/          odds provider client and odds maths
  promos/        promotion types and the optimizer for each
  bets/          bet log, bankroll rules, closing-line value
  api/           FastAPI service
  cli.py
web/             React and TypeScript PWA
```

- The engine is a library of typed, tested functions. The CLI, the API and the web app are
  thin layers over it.
- Every outside data source sits behind an adapter, so a provider can be replaced.
- Tests never call a live service.
- Responses are cached, because odds providers charge by request.

## Decisions

Settled by the owner on 2026-12-10:

| Decision | Choice |
|----------|--------|
| Audience | A personal tool for the owner |
| State | Pennsylvania |
| Paid services | Free tiers first, upgrading later |
| Front end | React and TypeScript |

Still open:

| Decision | Recommendation |
|----------|----------------|
| Web app or native apps | PWA first; wrap it for the stores later if needed |
| Projection source | Compare free, documented options in Phase 0, starting with the nflverse rankings data. Sleeper's undocumented projections endpoint is an option only if Sleeper's terms allow it |
| Odds provider | Compare free tiers in Phase 0. The Odds API's is reported as 500 credits a month |
| Hosting | Choose in Phase 4 |

When to move a service off its free tier:

| Service | Upgrade when |
|---------|--------------|
| Odds data | Prop lines are needed every day as projection input, or the Phase 6 bet list needs fresher prices than on-demand fetching gives |
| Projections | The free source lacks statistic-level projections, or breaks during a season |
| Hosting | Alerts need an always-on service |

## Risks

| Risk | Mitigation |
|------|------------|
| A law, a tax rule or a provider's terms change | Re-read them every year before the season, as [#11](https://github.com/JustinGOrefice/Sports-Tools/issues/11) tracks |
| A data source changes or disappears | Adapters, synthetic fixtures and a second source identified in Phase 0 |
| A free odds quota is too small for a feature's refresh rate | Fetch on demand, cache, show each price's age, and upgrade at the points listed under "Decisions" |
| Confidence figures look precise but are miscalibrated | Label them as unchecked until Phase 7, then publish the calibration results |
| Sportsbooks limit accounts that mostly play promotions | Show unhedged options and leave the choice to the owner |
| Store review rejects or restricts the app | The PWA needs no review; treat native as optional |
| The fantasy season ends before the engine is ready | Build against 2026 data in the offseason and target the 2027 draft |

## Sources

- [Sleeper API documentation](https://docs.sleeper.com/)
- [Sleeper General Terms of Use](https://support.sleeper.com/en/articles/5486620-general-terms-of-use)
- [Pennsylvania Gaming Control Board guidance on proxy wagering](https://gamingcontrolboard.pa.gov/sites/default/files/2026-09/PGCB%20Ltr%20to%20iGaming%20and%20Sports%20Wagering%20Holders-Operators%20RE%20Guidance%20on%20Monitoring%20Accounts%20for%20Proxy%20Wagering%20-%2010.3.2023.pdf)
- [58 Pa. Code § 1408a.4](https://regulations.justia.com/states/pennsylvania/title-58/part-vii/subpart-q/chapter-1408a/section-1408a-4)
- [Pennsylvania Department of Revenue on gambling and lottery winnings](https://www.pa.gov/agencies/revenue/forms-and-publications/pa-personal-income-tax-guide/gambling-and-lottery-winnings)
- [Kiplinger on the federal limit on gambling loss deductions](https://www.kiplinger.com/taxes/new-gambling-loss-deduction-limit)
- [DraftKings Sportsbook terms of use](https://sportsbook.draftkings.com/legal/us-terms-of-use)
- [FanDuel terms of use](https://fanduel.com/terms)
- [Apple App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/)
- [Apple developer forum report on gambling-related content](https://developer.apple.com/forums/thread/836211)
- [Legal Sports Report on Pennsylvania sports betting](https://www.legalsportsreport.com/sports-betting-states/pennsylvania/)
- [nflreadpy](https://pypi.org/project/nflreadpy/), the Python package for nflverse data
- [The Odds API](https://the-odds-api.com/) and a
  [third-party pricing comparison](https://oddspapi.io/blog/odds-api-pricing-2026-comparison/)
