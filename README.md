# Sports Tools

A personal fantasy football and sports betting assistant: start/sit and waiver calls for Sleeper leagues, and the best use of sportsbook promotions.

So far it reads your Sleeper leagues, projects each of your players' points under each
league's scoring, recommends who to start, with a confidence for each call, and ranks the
free agents worth picking up, with a drop for each. It flags what a change before kickoff
can still fix in the lineups you have set: a starter on a bye, ruled out or questionable,
and an empty slot. It gives the chance to win each week's matchup, as you have set the
lineup and with the start/sit changes, the chance to make each league's playoffs and to win
its title through its playoff bracket, and what rides on each game across your lineups,
your opponents' and your open bets. It looks back as well, and grades the lineups you set,
the picks you drafted, the trades you made and the players you picked up and dropped. It
also values the sportsbook promotions you enter and picks the best play for each, lists the
prices at your books that beat the fair price, and keeps a log of your bets with their
return and closing-line value. A backtest replays past seasons to check the projections and
the confidence figures. A web app shows most of it in a browser on your own computer: the
lineup and waiver calls, the lineup alerts, the chance to win each matchup and each
league's title, what rides on each game, the review of your season, the promotions, the
smart bets, the bet log and the backtest. [ROADMAP.md](ROADMAP.md) has the plan, the phases
and the legal and compliance rules that all work here follows.

This is a personal project. It is not affiliated with Sleeper, FanDuel, DraftKings, the NFL
or nflverse, and nothing in it is betting advice. Sports betting is for people aged 21 and over. If
gambling is a problem for you or someone you know, call 1-800-GAMBLER.

## Quick start

It needs [uv](https://docs.astral.sh/uv/), which installs Python 3.15 for the project.

```bash
uv sync                       # create .venv with the project and its dev tools
cp .env.example .env          # then set SLEEPER_USERNAME in .env
uv run sports-tools leagues   # your leagues, with each one's starting slots and scoring
uv run sports-tools lineup    # your current lineup and bench in every league
uv run sports-tools projections   # projected points this week for each of your players
uv run sports-tools start-sit     # who to start in each league, and what to change
uv run sports-tools alerts        # starters on a bye, hurt or missing in the lineups you have set
uv run sports-tools matchups      # the chance to win this week's matchup in each league
uv run sports-tools playoffs      # the chance to make each league's playoffs and to win its title
uv run sports-tools exposure      # what rides on each game: your starters, your opponents' and your bets
uv run sports-tools waivers       # the free agents worth picking up, and who to drop
uv run sports-tools review        # how the lineups you set did, week by week
uv run sports-tools review draft  # how the picks you drafted have turned out
uv run sports-tools review trades # what each side of your trades got afterwards
uv run sports-tools review waivers  # what the players you picked up and dropped did next
uv run sports-tools promos        # the best play for each sportsbook promotion you have
uv run sports-tools smart-bets    # the prices at your books that beat the fair price
uv run sports-tools bets report   # the return and closing-line value of the bets you log
uv run sports-tools backtest      # how the projections and the confidence figures did on past weeks
scripts/serve.sh                  # the web app at http://127.0.0.1:8000 (needs Node.js)
```

`--league <id or part of the name>` shows one league, and `--username` overrides the
setting. `--week 15` on `projections`, `start-sit`, `waivers`, `alerts`, `matchups` and
`exposure` looks at a later week, and on `review` at that week alone. Those six read each
lineup as it is set now, so they refuse a week that is over, and an earlier season, and
point to `review`, which grades the lineups you set then. `playoffs` refuses an earlier
season the same way. `--season 2025` looks at another season with `leagues`, `lineup` and
`review`. `uv run sports-tools --help` lists everything.

## Sleeper

The tool reads Sleeper through its [documented API](https://docs.sleeper.com/), which is
read-only and needs no login, so it can never change a lineup or submit a claim. It calls
only documented endpoints and stays far below Sleeper's limit of 1,000 calls a minute.

Responses are cached in your user cache directory, outside the repository: rosters,
matchups and playoff brackets for five minutes, transactions for fifteen, leagues and
drafts for up to an hour, and the player list for a day, as Sleeper asks. `--refresh`
fetches everything again except the player list. Set `SPORTS_TOOLS_CACHE_DIR` to keep the
cache somewhere else.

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
  position, missed under the same scoring, made 6% wider. The miss is measured by
  projecting each earlier week from only what was known before it, and the 6% is the
  setting that the [backtest](#backtest) fitted best.
- **Games** is how many past games the projection rests on.

These figures are estimates. The [backtest](#backtest) checks them against past seasons,
counting only players who went on to play and using each game's betting line as it stood
near kickoff, so it says nothing about injuries or late scratches.
Quarterbacks, running backs, receivers, tight ends and kickers are projected. Team
defences and individual defenders are not.

### A second source: the usage model

`projections`, `start-sit`, `waivers`, `matchups`, `playoffs`, `exposure`, `review` and
`backtest` take `--source model`, and `SPORTS_TOOLS_PROJECTIONS=model` in `.env` sets it
for every command and for the web app's service. The baseline stays the default.

```bash
uv run sports-tools start-sit --source model
```

- **Usage.** The model takes a player's share of his team's pass attempts, carries and
  targets, weighted heavily towards his latest games, and his share of the offence's
  snaps, which shows a change of role before the statistics do. The share is multiplied
  by the attempts, carries and targets his team is expected to have.
- **Efficiency.** Completions, yards and touchdowns for each chance come from his games
  this season and last, pulled towards the average for his position. Touchdowns are
  pulled hardest.
- **Matchup and team totals.** Yards are scaled by what the opposing defence has allowed
  for each chance, and yards and touchdowns by the points the betting lines expect from
  his team. Neither moves a statistic by more than 20%.
- **Blend.** The result is four parts model to one part baseline. Kickers, and the
  statistics the model leaves alone, such as fumbles, keep the baseline's figures.
- **What it leaves out.** It does not know who is injured, so an absent teammate's
  chances are not handed to anyone. It does not use player prop lines, which need a paid
  odds plan.

Its settings were fitted on the 2013 to 2019 seasons and on no later one.
`sports-tools backtest --compare` scores it beside the baseline on the same players and
weeks: see [Backtest](#backtest). The +/- figures are measured from the model's own past
misses, with the 6% that was fitted for the baseline, and the backtest says whether that
setting still fits.

The statistics and schedules come from [nflverse](https://github.com/nflverse), which
publishes them under [CC BY 4.0](https://github.com/nflverse/nflverse-data/blob/main/LICENSE.md),
and are read with [nflreadpy](https://pypi.org/project/nflreadpy/). The table that links
nflverse players to Sleeper's comes from
[DynastyProcess](https://github.com/dynastyprocess/data). The usage model also reads
nflverse's snap counts, which start in 2012, and nflverse's table of players to match
them. If the snap counts cannot be loaded, the commands carry on without them. The
downloads are kept for up to a day in your user cache directory, outside the repository,
and what is built from them for six hours, so the first run after that is slower than the
rest.

## Start/sit

`sports-tools start-sit` picks the lineup with the most expected points in each league,
filling every starting slot, flex and superflex included. It lists the changes from your
current lineup first, then each call. With made-up players, and some rows left out:

```
Synthetic League (2026), week 15: Synthetic Squad
  Projected points: 55.3 now, 66.2 with these changes (+10.9).
  Changes from your current lineup
    Start Flex Option (WR, GB) [Questionable] at FLEX, which is empty now (+10.9)
  Recommended lineup
    Slot        Start                                       Opp   Points   +/-  Confidence
    QB          Quinn Backer (QB, KC)                       DAL     18.2   6.4  84%
                  - Projected for 18.2 points, 8.0 more than Tad Ender, who would come into the lineup in his place.
    FLEX        Flex Option (WR, GB) [Questionable]         @DET    10.9   5.1  54% coin flip  NEW
                  - Fills a slot that is empty now.
                  - Projected for 10.9 points, 0.7 more than Tad Ender, who would come into the lineup in his place.
                  - That gap is small next to how far these projections usually miss (about 5.1 and 5.0 points), so this is close to a coin flip.
                  - Listed Questionable: check that he is active before kickoff. If he is not, start Tad Ender.
  Bench
    BN          Tad Ender (TE, DET)                         GB      10.2   5.0  46% to outscore Flex Option, a coin flip
                  - Projected for 10.2 points, 0.7 fewer than Flex Option at FLEX.
```

`start-sit --html reports/week15.html` also writes the report as one HTML page, with each
team's waiver targets under its lineup. The page
loads nothing from the internet, so you can send the file to your phone and open it there.
It holds your real league data: `reports/` is ignored by git, and the page should not be
committed or posted anywhere.

- **Confidence** is the probability that the starter outscores the best alternative, which
  is the player who would come into the lineup if the starter sat. It treats the two
  scores as independent, each spread around its projection by the +/- figure. Two players
  in the same game can be linked by a named setting, which is zero because the
  [backtest](#backtest) found no link between them. A call within 5 percentage points of
  50% is a coin flip, and the report says so. The +/-
  figures hold the 6% that the [backtest](#backtest) of the 2025 and 2026 seasons fitted
  best. The confidence figures are estimates. The backtest checks them against past
  seasons on made-up leagues, counting only players who went on to play and using each
  game's betting line as it stood near kickoff. It does not check them on your own
  rosters, and it does not check the waiver percentages or bids at all.
- A change is a player coming into your lineup or going out of it. A player who starts
  now and still starts is never listed as a change or marked `NEW`, whichever slot he is
  in, and the lineup keeps your starters in the slots they are in wherever it can. When
  the player coming in only fits a slot another starter holds, that starter has to move.
  The move is listed under the change it makes room for, as
  `To make room, move Third Back from FLEX to RB. He starts either way.`
- A starter is never swapped for a bench player projected for the same points.
- A change that is close to even is still listed, and marked, as in
  `Start Spare Passer (QB, KC) at QB in place of First Passer (QB, DAL) (+0.2, a coin flip)`.
  The player coming in is projected a little higher, and is about as likely to score
  fewer points as more, so keeping your starter is a fair choice.
- Under each call are the main reasons for it: the gap to the alternative, who a new
  starter replaces and why, and anything to check, such as an injury status or a
  projection that rests on only a few games.
- A player whose game has kicked off is locked where he is. A player on a bye, or listed
  as out, doubtful, on injured reserve or suspended, is not started. A questionable
  player stays in the running at his full projection, with a warning.
- A starter with no projection, such as a team defence, is left where you have him.
  Players on your reserve and taxi lists are not considered.

The tool only recommends. Sleeper's API is read-only, so you make the changes in Sleeper.

## Lineup alerts

`sports-tools alerts` checks the lineup you have set in each league for anything a change
before kickoff can still fix. It uses no projections, so it is quick to run on the morning
of the games, and it covers every starter, team defences and kickers included. With
made-up players:

```
Lineup alerts for week 15 of 2026: 3 to look at

Synthetic League (2026): Synthetic Squad
  RB          Hurt Runner is listed Out. His game kicks off Sun Dec 20, 1:00 PM EST.
              You could start: Spare Back (RB, KC).
  WR          Flex Option is listed Questionable: check that he is active before kickoff. His game kicks off Sun Dec 20, 1:00 PM EST.
              If he sits, you could start: Wade Receiver (WR, MIA).
  FLEX        Nobody starts here.
              You could start: Spare Back (RB, KC), Tad Ender (TE, DET).
```

- It flags an empty starting slot, a starter on a bye or without an NFL team, a starter
  listed as out, doubtful, on injured reserve or suspended, and a starter listed as
  questionable. The first four score nothing as they stand. A questionable starter is
  only a warning.
- Under each alert are the bench players who could take the slot: those whose position
  fits it, whose game is still to come and who are not ruled out. It does not rank them.
  `start-sit` says which one to start, because that takes the projections.
- A starter whose game has kicked off is locked, so he is not checked. Once every game of
  the week has kicked off there is nothing left to fix, and the report says so.
- A best-ball league is skipped, because Sleeper sets its lineup. So is a team Sleeper
  lists no game for in a week of the league's playoffs, because it has a bye or is out.
- `--league` checks one league, and `--week` another week, such as next week for its byes.
- The injury statuses come from Sleeper's player list. Sleeper asks that the list is
  fetched at most once a day, so a status can be up to a day old, and `--refresh` does
  not fetch it again. The report says when the list was fetched. Check the latest news
  before kickoff.
- Players on your reserve and taxi lists are not named as options, because starting one
  takes a roster move first.
- The web app has the same alerts, in the same words, on its Alerts page, and the Leagues
  page counts them for each league.

## Matchups

`sports-tools matchups` gives the chance to win this week's matchup in each league, with
the lineup you have set and with the changes `start-sit` recommends. With made-up players,
on a Saturday:

```
Synthetic League (2026), week 15: Synthetic Squad against Rival Squad
  Chance to win: 20% with your lineup as set, 35% with the start/sit changes.
  Projected score: 51.3 ± 15.5 as set and 60.7 ± 17.0 with the changes, against 69.6 ± 15.5.
  The start/sit changes
    Start Spare Back (RB, KC) at FLEX in place of Hurt Runner (RB, SEA) [Out] (+9.4)
  A riskier or steadier choice
    No bench player raises the chance to win by 0.5 percentage points or more, so the lineup with the most expected points also gives the best chance.
  Your starters as set
    Slot        Player                                      Opp   Points   +/-
    QB          Quinn Backer (QB, KC)                       DAL     19.6   8.3
    RB          Rush Carrier (RB, DAL)                      @KC     11.2   8.4
    WR          Wade Receiver (WR, MIA)                     BUF     12.4   8.0
    TE          Tad Ender (TE, DET)                         GB       8.1   6.0
    FLEX        Hurt Runner (RB, SEA) [Out]                 NYJ      0.0        ruled out
  Starters for Rival Squad
    Slot        Player                                      Opp   Points   +/-
    QB          Other Passer (QB, BUF)                      @MIA    18.2   8.3
    RB          Rival Back (RB, GB)                         @DET    13.0   8.4
    WR          Rival Wideout (WR, NYJ)                     @SEA    14.1   8.0
    TE          Rival Tight (TE, LAR)                       @SF      6.9   6.0
    FLEX        Early Bird (WR, NE)                         MIN     17.4        scored
```

- Each starter's score is treated as the start/sit calls treat it: spread normally around
  his projection, with the projection's spread as one standard deviation. A team's score
  is the sum of its starters', so the gap between the two scores is normal too, and the
  chance to win is the chance the gap is above zero. Nothing is simulated: under these
  assumptions the figure is exact. Two players in one game, on either team, are linked by
  the same setting as the start/sit calls, which the backtest measured at 0.
- Your opponent's lineup counts as it is set now. When it has a slot that will not score as
  it stands, the report says they may still change it.
- A starter whose game is over counts at his points in Sleeper. One whose game is on counts
  at his points so far and the share of his projection for the time left on the clock,
  taking a game to last three and a half hours and to score at an even rate. That is
  rough, so the report names those games and asks you to run it again once they end.
- A starter on a bye, without an NFL team or ruled out counts as 0, as does a starter with
  no projection, such as a team defence. The report names each one without a projection,
  on either team. A questionable starter counts in full, as in `start-sit`.
- **A riskier or steadier choice.** The lineup with the most expected points does not
  always give the best chance to win: a team expected to lose needs a score that can swing
  high, and one expected to win a steady one. For each bench player, the report checks
  starting him in place of the starter `start-sit` would take out, and lists each swap
  that raises the chance to win by half a percentage point or more. The spreads depend
  only on a player's position and projection size, so two players seldom differ enough in
  risk to make up for fewer points, and most weeks the report says the recommended lineup
  is also the best chance.
- **A playoff round over two weeks.** When the league's playoff rounds, or its final, last
  two weeks and Sleeper pairs the same two teams in both, the chance to win is for the
  round: the team that scores more over both weeks wins it. The other week's gap is added
  to this week's, and so is its spread, with the two weeks independent, as `playoffs` adds
  them. The riskier or steadier choice is weighed over the round too, so a team behind
  after the first week is shown the players who can swing high. In the second week, with
  made-up players:

  ```
    Chance to win the round of weeks 15 and 16: 41% with your lineup as set, >99% with the start/sit changes.
    Final score in week 15: 100.00 against 98.00, so you start week 16 2.00 points ahead.
    Projected score in week 16: 55.3 ± 1.0 as set and 66.2 ± 1.4 with the changes, against 57.6 ± 1.2.
  ```

  The other week counts at Sleeper's points once its games are over, as set with the points
  so far while they are on, and, before anyone has set a lineup for it, with the lineup
  `start-sit` would set for each team, with today's injury statuses. When Sleeper pairs
  other teams in the round's other week, the chance is for this week alone, and the report
  says so.
- A best-ball league is skipped, and so is a team with no opponent this week: a bye or an
  exit in the league's playoffs, or a league without head-to-head games. So is everything
  once the week's last game has kicked off. A league that also plays each team against the
  median score says that game is left out.
- `--league` looks at one league, `--week` at another week and `--source model` uses the
  usage model's projections.
- The backtest checks the start/sit calls against past seasons, not this chance to win.
  The output is real league data, opponents included, so it stays out of the repository.
- The web app's league page shows the same figures and words on its Matchup tab.

## Playoffs

`sports-tools playoffs` gives the chance to win each league's championship, through the
playoff bracket Sleeper keeps for it. With made-up teams, before round 1:

```
Chances in the playoffs, from week 15 of 2026

Synthetic League (2026): Synthetic Squad
  Chance to win the title: 13%. Chance to reach the final: 25%.
  Next: round 1, in week 15, against Made-Up Mavens. Chance to win it: 65%.
  Each team that can still win it, with its chance to reach the final and to win it:
    Team                                      Final  Title
    Rival Squad                                 66%    41%
    Placeholder Pros                            62%    29%
    Synthetic Squad (you)                       25%    13%
    Sample Sluggers                             21%     8%
    Fixture Foes                                17%     6%
    Made-Up Mavens                               9%     3%
```

- Each match goes to the team that scores more over its round, and each team's score in a
  week is figured as `matchups` figures it. The weeks and the rounds are independent, so
  the chance is worked out exactly through the bracket, without a simulation. For one week
  it gives the same chance as `matchups` does for the lineups as set.
- This week's lineups count as they are set, with the points scored so far. In a later
  week every team, yours included, counts with the lineup `start-sit` would set, and with
  today's injury statuses. A week of a round that has been played counts at Sleeper's
  points.
- A round lasts one week or two, by the league's settings. A round over two weeks goes to
  the team that scores more over both, and the report says so.
- The games for third and fifth place are left out: the title game is the last match a
  team reaches by winning. A team with a bye is sure of its next round.
- Before the playoffs start, the chance to win the title takes in every bracket the
  regular season's games left may seed, as the chance to make the playoffs below
  describes. Where that chance is left out, it uses the bracket Sleeper has filled from
  the standings as they are, says the games still to play can change it, and says so when
  that bracket leaves your team out.
- A best-ball league is skipped, and so is a league without playoffs.
- A league that re-seeds its bracket after each round pairs the best seed left with the
  worst, which the bracket as drawn does not follow. With two rounds, semifinals and a
  final, that changes no game, so the chance is given. With more rounds the title chance
  is left out while it is open, with the reason, and the chance to make the playoffs below
  is still given. A team that is out, and the winner once the final is played, are named
  as before.
  Following the re-seeding is
  [#66](https://github.com/JustinGOrefice/Sports-Tools/issues/66).
- `--league` looks at one league and `--source model` uses the usage model's projections.
  It has no `--week`: it looks ahead from the week it is now.
- The output is real league data, other teams included, so it stays out of the
  repository.
- The web app's league page shows the same figures and words on its Playoffs tab.

While the regular season has games left, it also gives each team's chance to make the
playoffs. With made-up teams, in the last week of the regular season, and the title
chance after it left out:

```
Synthetic League (2026): Synthetic Squad
  Chance to make the playoffs: 71%.
  4 of 8 teams make it, after the games of week 14.
  Each team's record and points, with its chance to make the playoffs:
    Team                                      Record    Points  Playoffs
    Rival Squad                                 10-3   1512.40      100%
    Placeholder Pros                             9-4   1478.15      100%
    Synthetic Squad (you)                        7-6   1402.88       71%
    Sample Sluggers                              7-6   1376.02       64%
    Fixture Foes                                 6-7   1421.30       52%
    Made-Up Mavens                               6-7   1350.66       13%
    Test Titans                                  4-9   1298.74        0%
    Demo Dynamos                                3-10   1240.12        0%
```

- The standings are Sleeper's: each team's record and the points it has scored. Teams
  rank by record, then by points scored, which is how Sleeper fills its bracket.
- The games still to play are the ones Sleeper lists, each team's score in them is
  figured as `matchups` figures it, and the rest of the season is played out 20,000
  times. The points that break a tie leave no exact sum to work out, so this one is a
  simulation, from a fixed seed: the same standings and lineups give the same chances.
- A team is shown at 0% or 100% only when its wins alone settle it. Otherwise a chance
  stays above 0% and below 100%, because a simulation cannot rule a team in or out.
- When the bracket gives byes, the report adds the chance of a first-round bye, and says
  your own while one is in your reach. A league that also plays the median each week
  counts that game too.
- It is left out, with the reason, for a league with divisions, a league whose standings
  do not match the weeks played, a week Sleeper has not paired every team in, and a
  bracket that does not follow the standings by record and then points.
- Each run of the games left ends in a seeding, and the title chance through each one
  is worked out exactly, as above, then weighted by how often the runs end in it. So the
  title chance counts the chance to make the playoffs and where a team would be seeded.
  Who plays whom first waits on those games, so no next match is named before the
  playoffs. A team whose wins leave it out has no title chance.

## Exposure

`sports-tools exposure` shows what rides on each NFL game this week, across every league
and your open bets: your starters in it, your opponents' starters in it, and the bets in
your log on it. With made-up players and bets, on a Thursday:

```
Exposure in week 15 of 2026: what rides on each game, as the lineups are set and the bets stand

Open bets: 3, with $25.00 of your own money on them.

Games still to finish
  DAL at KC, Sun Dec 20, 1:00 PM EST
    For you: 37.5 points to come
      Quinn Backer (QB, KC): 19.5 in Synthetic League and 18.0 in Second League
      Kick Booter (K, KC): no projection in Synthetic League
    Against you: 12.0 points to come
      Rival Back (RB, KC): 12.0 in Synthetic League
    Open bets: $20.00 of your own money, to win $18.18
      #1 Kansas City Chiefs -6.5 -110 at FanDuel, $20.00
  BUF at MIA, Sun Dec 20, 4:25 PM EST
    For you: 9.0 points to come
      Wade Receiver (WR, MIA): 9.0 in Synthetic League
    Against you: 7.0 points to come
      Rival Wideout (WR, MIA): 7.0 in Second League
    Open bets: $0.00 of your own money, to win $15.00
      #2 Miami Dolphins moneyline +150 at FanDuel, $10.00 bonus bet

Players in more than one lineup or bet
  Quinn Backer (QB, KC): for you in Synthetic League (19.5) and Second League (18.0)

Open bets on no game above
  #3 open: Chiefs ML + Dolphins ML (parlay) +250 at FanDuel, $5.00
      Parlay: Chiefs and Dolphins, Sun Dec 20, 1:00 PM EST. Placed Thu Dec 10, 4:00 PM EST.

Leagues left out
  Third League: Sleeper lists no opponent for this team this week.
```

- Each starter counts for the points he still has to score under that league's scoring,
  as `matchups` counts them: his projection, or in a game that is on, the share of it for
  the time left. Both lineups count as they are set now. A starter on a bye, ruled out or
  without an NFL team rides on nothing and is left out, as is a game that is over. A
  league that `matchups` skips is left out for the same reason.
- **Players in more than one lineup or bet** lists anyone in two places or more: the
  week's lineups, yours or your opponents', and the props on him. Each shows the leagues
  he starts in for you and against you, and his open bets with your money on them.
- **Bets.** An open bet counts on a game that kicks off on the bet's day when every team
  its game names, by nickname such as "Chiefs", plays in that game. A bet logged with
  `bets add --game` always does. One logged without a kickoff, on another week or sport or
  on more than one game, such as a parlay with legs in two games, is listed apart, and so
  is one on a game that is over and not yet settled. "Of your own money" leaves out bonus
  bets, which put none at risk; "to win" is the profit, without the stake back. The log is
  `SPORTS_TOOLS_BETS_FILE`, as for `bets`; without one, only the lineups count.
- **Props.** A prop logged with `--player` counts on its player as well as on its game,
  when he starts in one of the week's lineups in that game. His name is matched in full,
  whatever its case, punctuation or a suffix such as Jr. An NFL prop whose game is in your
  own words and names no team, such as `--event "Passing yards"`, is tied to the game
  through its player, when it kicks off that day. A prop on a player in no lineup, or on a
  name two starters share, counts on its game alone.
- `--league`, `--week` and `--source model` work as for `matchups`.
- It shows what rides where and gives no advice on it. The output is real league and bet
  data, so it stays out of the repository.

## Waivers

`sports-tools waivers` ranks the free agents worth picking up in each league, each with the
player to drop for him. With made-up players:

```
Synthetic League (2026), week 15: Synthetic Squad
  Waiver targets for weeks 15 to 17
    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): +15.0 points, >99% to add points
         - Suggested bid: $25 of the $63 you have left.
         - Week 15: starts at FLEX for a projected 18.5 points, and Flex Option leaves your lineup (+7.5).
         - Week 17: starts at FLEX for a projected 18.5 points, and Flex Option leaves your lineup (+7.5).
         - Dropping Tad Ender costs your lineup nothing in these weeks.
  Most added on Sleeper and free in this league
    New Signing (RB, KC): 700 adds in the last 24 hours. He has no projection.
```

- **The points** are what the move adds to your best lineup, summed from this week to week
  17. That covers this week and the rest of the season, favours your weakest positions,
  because a pickup there takes a slot from your weakest starter, and counts byes on both
  sides. A free agent who would only sit on your bench adds nothing.
- **The drop** is the player whose loss costs your lineup least over those weeks. With an
  open roster spot nobody is dropped. A player with no projection, one ruled out by
  injury and one whose game has started are never suggested as the drop.
- **No move this week** is a normal result. A target is listed only when the move adds
  points and the probability that it does is more than 5 percentage points from 50%.
- **The bid**, in leagues with a waiver budget, is a rule of thumb from the size of the
  gain: at most half of what you have left. It knows nothing about how your league bids.
- **Sleeper's trending adds** are not mixed into the points. They settle ties and are given
  as a reason. The most-added free agents the projections do not rate are listed apart,
  because a wave of adds is often the first sign of a change in a player's role.
- Each target is judged alone, against your roster as it is now. A dropped player's worth
  as cover for an injury, and his worth next season in a keeper or dynasty league, are
  not counted, so look at the drop before you make it.
- A team with no players gets no targets. In a league that drops a team each week, Sleeper
  shows a team that is out without players, and such a team can claim nobody.

`--html FILE` writes the same page as `start-sit --html`. The trending data is Sleeper's.

## Review

`sports-tools review` looks back at your own decisions: the lineups you set, with
`review draft` the picks your team made in [the draft](#the-draft), with `review trades`
what each side of [your trades](#trades) got afterwards, and with `review waivers` what
the players you [picked up and dropped](#waiver-moves) did next.

For every finished week of the season it sets your lineup beside two others made from the
same players: the best lineup there was, picked with the results in hand, and the lineup
`start-sit` would have picked before the games. With made-up players, and some rows left
out:

```
Review of the lineups you set in weeks 1 to 14 of 2026
Projections: the baseline, an average of each player's recent games.

Synthetic League (2026): Synthetic Squad
  3 weeks reviewed, from week 5 to week 14.
  Your lineups scored 193.58 points. The best lineup there was each week comes to 212.18, so 18.60 points stayed on your bench, 6.20 a week: you got 91% of what was there.
  The tool's lineups would have scored 196.08, which is 2.50 more than yours, 0.83 a week, and 92% of what was there. That difference is made of:
    -3.50 from 2 calls between two players who both played. The tool's pick outscored yours 1 time, and yours outscored its pick 1 time. It stated 69% on average for its picks.
    +6.00 from replacing 1 starter of yours who did not play. The replay only knows that afterwards, where the tool sits a player once Sleeper lists him as out.
  Record: 1-1 as played. With the tool's lineups against the same opponents' scores: 2-0. With the best lineups: 2-0.

  Week     Yours      Best  On bench      Tool  Tool - yours  Result
     5     59.00     71.60     12.60     67.50         +8.50  Lost 59.00 to 60.00
    13     67.42     67.42      0.00     67.42         +0.00  Won 67.42 to 50.00

  Week 5
    The tool would have started
      Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50. It stated 55%.
    The best lineup started
      Hurt Runner (RB, 9.10) at RB in place of Rush Carrier (RB, 5.00): +4.10
      Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50
  Week 13: you set the best lineup there was, and the tool would have set the same one.
```

`--week 13` reviews that week alone, `--season 2025` another season, and `--source model`
picks the tool's lineups with the [usage model](#a-second-source-the-usage-model).
`--html reports/review.html` also writes the review as one HTML page, laid out as the web
app's Review page: a section for each league, with its table, and a card for each week.
`review draft`, `review trades` and `review waivers` take `--html` too, and their pages
have a card for each draft, trade or move. Like the start/sit page, a review's page loads
nothing from the internet and holds your real league data, so keep it under `reports/`.

- **Two different questions.** The best lineup is hindsight. It shows what was on your
  bench, and nobody sets it every week, the tool included. The tool's lineup is the
  decision: what `start-sit` would have told you, from your lineup and bench as they
  were, with the week projected from only the results before it. The gap between your
  lineups and the tool's is the part of the bench points that could have been known.
- **Points** are Sleeper's own, under the league's rules. Results keep two decimal
  places here, where the projections in the other reports are estimates and get one.
- **Calls.** Where you and the tool started different players and both played, the points
  they scored settle the call. The line counts how often each of you was ahead, and
  gives the probability the tool stated for its picks and how many of those calls it
  rated a coin flip. One season is a few dozen calls at most, which is too few to judge
  the percentages by. The [backtest](#backtest) checks them on thousands.
- **Starters on a bye** are counted on a line of their own. The schedule says so before
  the week and the tool never starts a player on a bye, so those points could have been
  known in full.
- **Starters who did not play** are counted apart as well. The replay sits a starter
  whose team played and who has no statistics for the week, and starts the next player,
  as the tool does once Sleeper lists a player as out. It only knows afterwards that he
  did not play, so treat that line as what a check of your lineup before kickoff could
  have saved at most.
- **Record.** Your results in the weeks with an opponent, and what they would have been
  with the tool's lineups and with the best lineups against the same opponents' scores.
- **Which weeks.** Every finished week in which your team had players. A week of the
  league's playoffs in which you had no game is left out. So is every week after your
  team was eliminated, in a league that drops a team each week, and so is a best-ball
  league, where Sleeper picks the lineup.

What it cannot tell you: Sleeper's past weeks do not say who was on the reserve or taxi
list, so every player who was not starting counts as bench, and the best lineup can hold a
player you could not have started without a roster move. Positions are the ones Sleeper
lists now. The replay uses each game's betting line as it stood near kickoff, and knows
nothing of the injury reports before a game.

The output holds your real league data, like the other reports, so it should not be
committed or posted anywhere.

### The draft

`sports-tools review draft` grades the picks your team made in each league's draft on what
the players have scored since. With made-up players, and some rows left out:

```
Review of your teams' picks in the 2026 drafts
Graded on weeks 1 to 14.

Synthetic League (2026): Synthetic Squad
  A snake draft of 5 rounds and 2 teams.
  Your team made 5 picks. The 3 with a going rate have scored 420.00 points where the going rate comes to 718.09, so they are 298.09 behind it. That is 2nd of the 2 teams.
  0 beat the going rate and 3 fell short of it. The best against it was Wade Receiver in round 1 (-4.67), and the worst Last Man in round 5 (-221.67).
  With the results in hand, 2 of your 5 graded picks were the best left at their position, and a player of the same position still on the board outscored the other 3.

  Pick   Player                               Points  Games  Going rate  Against it  Best still on the board at his position
  1.01   Wade Receiver (WR)                   245.00     14      249.67       -4.67  Sore Catcher 336.00, picked 1.02, and 1 other scored more too
  3.01   Rush Carrier (RB)                     70.00     14                          Spare Back 126.00, picked 4.01
  4.02   Sam Signal (QB)                      207.20     14                          nobody scored more
```

- **Points** are worked out from nflverse's statistics for the finished weeks, under the
  league's own rules. Sleeper's own points only cover the players a team had, and a
  draft is graded against players nobody picked as well, so the figures can differ a
  little from Sleeper's.
- **The going rate** of a pick is the average scored by the players of the same position
  picked nearest to it: up to three before it and three after. It says what the league
  got for that position at that point in the draft, so a pick ahead of it did better
  than the going price and a pick behind it did worse. A position needs at least three
  picks in the draft to have one. The first players picked at a position have nobody
  before them, which flatters them a little.
- **Your place** is among the teams that drafted, by the points their picks are ahead of
  or behind their going rates. A pick counts for the team it was made for, whoever
  entered it: you, a co-owner, the commissioner or the manager before you.
- **Traded picks** count for the team that made them. A pick your team made with a pick
  it traded for is in your table, marked `*`, and counts towards your figures. A pick of
  your own that you traded away is listed under your table with the player the other
  team took, graded the same way, so you can see what you gave up. Sleeper leaves a
  traded pick in its first owner's column of the draft board, which is how the review
  tells. What the pick was traded for is in `review trades`.
- **Best still on the board** is hindsight: the player of the same position who was
  picked later, or not drafted at all, and has scored the most, if he has scored more
  than your pick. A player taken in another of the league's drafts, such as a draft for
  veterans held apart from the one for rookies, was not on the board.
- **Both measures are results.** An injury counts against a pick as much as a bad choice
  does, and nobody knew either on draft day. The tool gave no advice on the draft, so
  there is no pick of its own to compare, as there is for a lineup.
- **Which drafts.** Every finished snake or linear draft Sleeper lists for the league.
  An auction is named and not graded. A keeper is shown and not graded, because he was
  not picked from the board. Team defences and individual defenders are not graded.
- **Which weeks.** Every finished week of the season. A draft that ended after the
  season had begun is graded on the weeks that kicked off after it only, and says so.
- **Keeper and dynasty leagues.** A pick there can be worth more than this season, which
  is all that is counted. Where rosters carry over, the players already on them were
  not there to pick and Sleeper does not say who they were, so only the players picked
  later and that year's undrafted rookies count as still on the board.

`--week` and `--source` belong to the review of the lineups and are refused here. The
output holds your real league data, so it should not be committed or posted anywhere.

### Trades

`sports-tools review trades` grades each trade your team made on what followed it. With
made-up players, and some rows left out:

```
Review of your teams' trades in 2026
Graded on weeks 1 to 14.

Synthetic League (2026): Synthetic Squad
  Your team made 2 trades. The players you got scored 54.00 points in your lineup, and the players you gave up 44.00 in the lineups of the teams that got them: +10.00 to you. By that measure you came out ahead in 1 and behind in 1.

  Week 10 trade with Rival Manager, graded on weeks 11 to 14.
    You got 30.00 points in your lineup from it, and Rival Manager got 16.00 in theirs from the players you gave up: +14.00 to you.
    Since the trade, wherever they played, the players you got scored 42.00 and the ones you gave up or released 40.00.
      Player                              In the lineup  Weeks started  Since the trade
    You got
      Flex Option (WR)                            30.00         3 of 4            42.00
    You gave up
      Tad Ender (TE)                              16.00         2 of 4            40.00
    To make room you released Hurt Runner (RB), who scored 0.00 since.
    You also got Rival Manager's 2027 round 2 pick, not valued here.
    You sent $10 of waiver budget to Rival Manager.
```

- **In the lineup** is what a player scored in the lineup of the team that got him, in
  the weeks after the trade, as Sleeper recorded it. Points on the bench, or after he was
  traded on or dropped, gave that team nothing. The verdict on each trade, and the count
  of trades you came out ahead in, use this measure.
- **Since the trade** is what a player scored in those weeks wherever he played, worked
  out from nflverse's statistics under the league's rules. It is hindsight: what a team
  would have had if he had stayed. A player released to make room for the trade counts
  among what you gave up here, because you lost him too.
- **Which weeks.** A week counts when its first game kicked off after the trade went
  through. A week of the league's playoffs without a game, and the weeks after a team
  was eliminated, count for nobody. Once your own team is out of the league, nothing
  later counts on any measure, and the review says so.
- **Weeks started** is out of the weeks he was on the active roster, as Sleeper lists it
  for each week. That list leaves out the reserve and taxi lists, so a week a player spent
  on IR counts as a week he was not on the roster.
- **Picks.** A pick of this season's draft is followed to the player taken with it, and
  he counts from the later of the trade and the draft. Any other pick is listed and not
  valued, because that needs a value for each pick. Waiver budget that changed hands is
  listed too.
- **Both measures are results.** An injury after a trade counts as much as a bad choice
  does. The tool gave no advice on the trade, so it has nothing of its own to compare.
- **What is read.** Sleeper's transactions, week by week from week 1 to the last
  finished week; only your team's completed trades are kept. Team defences and
  individual defenders have no statistics here, so they count only in the lineup.

`--week` and `--source` belong to the review of the lineups and are refused here. The
output holds your real league data, so it should not be committed or posted anywhere.

### Waiver moves

`sports-tools review waivers` grades each waiver claim and free-agent move your team made
on what the players did next, and lists the claims that failed. With made-up players, and
some rows left out:

```
Review of your teams' waiver claims and free-agent moves in 2026
Graded on weeks 1 to 14.

Synthetic League (2026): Synthetic Squad
  Your team made 2 moves that went through, picking up 2 players and dropping 1, for $15 of waiver budget. 1 claim failed.
  The players you picked up scored 86.00 points in your lineup. Since the moves, wherever they played, the players you picked up scored 123.00 and the players you dropped 0.00: +123.00 to you.
  With the results in hand, 1 of your 2 graded pickups was the best free agent at his position, and a free agent of the same position outscored the other 1.

  Week 6 free-agent move, graded on weeks 6 to 14.
      Pickup                              In the lineup  Weeks started  Since the move  Best free agent at his position since
      Spare Back (RB)                             72.00         8 of 9           81.00  Hot Hand 126.00

  Week 9 waiver claim for $30 that failed. Rival Manager's claim for $35 took him.
    Sore Catcher (WR) scored 144.00 since.
    You would have dropped Flex Option (WR), who scored 63.00 since.
```

- **In the lineup** is what a pickup scored in your lineup in the weeks after the move, as
  Sleeper recorded it. Points on the bench, or after he was dropped or traded, gave your
  team nothing.
- **Since the move** is what a player scored in those weeks wherever he played, from
  nflverse's statistics under the league's rules, for the pickups and for the players
  dropped. It is hindsight: what you would have had if either had been started every
  week. A pickup into an open spot drops nobody, so he counts in full.
- **Weeks started** is out of the weeks he was on your active roster, as Sleeper lists it
  for each week. That list leaves out the reserve and taxi lists, so a pickup you put
  straight on IR shows no week on the roster.
- **Best free agent** is the player of the same position who was on nobody's roster that
  week and went on to score the most, if he scored more than your pickup. Who was free is
  read from the rosters Sleeper shows for that week, once the week's moves were made. A
  player another team had on IR or its taxi squad is not shown there, so he counts as
  rostered when a later week lists him on a roster with no claim or free-agent move
  putting him there. Hindsight again.
- **Failed claims** are listed with the bid, the claim that took the player where another
  did and whose it was, Sleeper's note on why, and what the player scored since.
- **Which weeks.** A week counts when its first game kicked off after the move went
  through. A week of the playoffs without a game counts for nothing. Once your team is out
  of the league, as in a league that cuts a team each week, nothing later counts on any
  measure, and the review says from which week Sleeper shows your team without players.
- **All three measures are results.** An injury after a pickup counts as much as a bad
  choice does. The tool's own waiver call for a past week is not replayed, so there is
  nothing of its own to compare. Team defences and individual defenders have no
  statistics here, so they count only in the lineup.

`--week` and `--source` belong to the review of the lineups and are refused here. The
output holds your real league data, so it should not be committed or posted anywhere.

## Promotions

`sports-tools promos` values each promotion you hold at FanDuel or DraftKings and picks the
bet that makes the most of it. You enter your promotions in `promos.toml`:

```bash
cp promos.example.toml promos.toml    # then replace the examples with your own
uv run sports-tools promos --list     # check the file; reads no prices and needs no key
uv run sports-tools promos            # the best play for each promotion
```

`promos.toml` is ignored by git. `--file` reads another file, and `SPORTS_TOOLS_PROMOS_FILE`
changes the default. Prices under 10 minutes old are reused; `--refresh` reads them again,
which costs credits. With made-up prices:

```
Promotions at Thu Dec 10, 4:00 PM EST

Sunday bonus bet: FanDuel bonus bet of $25.00
  Expires Sun Dec 20, 11:59 PM EST
  Best play:
    Dallas Cowboys moneyline +180 at FanDuel
      Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST
      Fair chance 34.4% from 2 books. Price seen 6 h 0 min ago.
      Only 2 books price this line, so its fair chance is a rough estimate, and so is the value worked out from it.
    Stake: the whole $25.00 bonus bet
    Expected value: $15.47, which is 62% of its face value
  With a hedge, on the same bet:
    Hedge: $30.00 on Kansas City Chiefs moneyline -200 at DraftKings. Price seen 6 h 0 min ago.
    Locks in $15.00: $15.00 if the first bet wins, $15.00 if the hedge wins.
```

- **Kinds.** Bonus bets, profit boosts, no-sweat bets, deposit matches, bet-and-get offers,
  parlay boosts, parlay insurance and a boosted price on one named bet.
  `promos.example.toml` shows the settings for each.
- **A boosted price** is the one kind that does not look for its bet. You name it: the
  game, the market by The Odds API's key, the side, the line and, for a prop, the player.
  The tool reads that one game, at a credit for each market named, and sets the boosted
  price against the fair chance from the books that price both sides of the line. A
  team's name fits every game it has to play, so the game is the first of them, and the
  promotion has to give the day of its game in `kickoff_to`, or its own `expires`: without
  one, the bet would pass to the team's next game once this one is over. When the game
  has kicked off, the report says so. Part of a name that fits two players, or both
  teams, is not guessed at: the report names the bets it fits. It
  also shows what the books pay for the same bet without the boost, and the hedge when
  your other book prices the other side.
- **A line with one side.** Books show a player's main line with an over and an under,
  and his other lines, such as "25 points or more", with the over alone. A margin cannot
  be taken out of one price. So a book that shows a boosted price's line that way counts
  by an estimate: the margin on the nearest line it prices in full, for the same player,
  is taken out of its one price. The report says how many of the books behind a fair
  chance were counted like that. It is a rougher figure than a full line gives: on real
  lines where the answer was known from other books it was about 2.8 points out on
  average, and a little high, against about 1 point between books that price both sides.
  When no book prices any line for the player in full, there is no fair chance, and the
  report gives the chance at which the boosted price breaks even beside the chances the
  ordinary prices imply.
- **Fair chance** is the average, across up to ten books that show the same line, of each
  book's prices with its margin removed. **Expected value** is what the promotion is worth
  on average at that chance. Both are estimates.
- **Best play** has the highest expected value. **With a hedge** has the most profit that
  is locked in by betting the other side at your other book, and it can be a different
  bet. Parlays get no hedge.
- A bonus bet you would win from a promotion counts at 70% of its face value unless the
  promotion sets `bonus_bet_value`.
- A play that fewer than four books price says so: its fair chance is a rough estimate,
  and so is the value worked out from it. That happens with a game more than a week
  away, which few books have priced. [Smart bets](#smart-bets) leave such a line out;
  here it is kept and marked.
- With [bankroll rules](#bankroll-rules) set, a stake or a hedge of your own money that
  is over them is marked with the rule that binds: the maximum stake, the budget or the
  loss limit. A hedge is checked with the first bet already placed, so the two together
  are held to the budget and the loss limit. Nothing is cut down, because a smaller hedge
  would not lock the profit in.
  A bonus bet's stake is not your money, and a deposit match's wagering is spread over
  many bets, so neither is held against a rule. A rules file or a bet log that cannot be
  read stops the command.
- **Dates and sports.** `expires` is when the bet has to be placed by, and says nothing
  about when its game is played. A promotion for the games of certain days takes
  `kickoff_from`, `kickoff_to` or both, as in `kickoff_to = 2026-12-12` for "any fight on
  December 11th and 12th", and games outside them are left out. `sport` is The Odds API's
  name for a sport, and a promotion that covers several takes a list, as in
  `sport = ["mma_mixed_martial_arts", "boxing_boxing"]`. A parlay can then take its legs
  from more than one of them. Each sport is read apart, so each costs a credit for each
  market: name the markets a promotion can use, as in `markets = ["h2h"]` for fights.
- Only moneylines, spreads and totals are priced, each market a promotion needs costs one
  credit, and a promotion's own terms still decide what qualifies. Read them before you bet.

The tool only reports. You place every bet yourself, and prices move, so check the price
at the book first. Every time is shown in Eastern time.

## Smart bets

`sports-tools smart-bets` lists the FanDuel and DraftKings prices that pay more than the
fair price, largest edge first, with a stake for each:

```bash
uv run sports-tools smart-bets                                  # stakes as a share of a bankroll
uv run sports-tools smart-bets --bankroll 500                   # stakes in dollars
uv run sports-tools smart-bets --bankroll 500 --max-stake 5     # with your own maximum stake
```

Once you have set your [bankroll rules](#bankroll-rules), plain `sports-tools smart-bets`
shows stakes in dollars that stay inside them, and the two flags can only lower a figure.

With made-up prices and `--bankroll 2000`:

```
Smart bets at Thu Dec 10, 4:00 PM EST
1 price at FanDuel and DraftKings beats the fair price by 1% or more, in 1 upcoming game.
Stakes are 25% of the Kelly amount on a budget of $2,000.00, with at most $40.00 on one game. Together they come to $2.93.

1. Dallas Cowboys moneyline +195 at FanDuel
     Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST
     Fair chance 34.3% from 6 books, which is a fair price of +192. Price seen 6 h 0 min ago.
     Estimated edge: 1.1%, or $1.14 for each $100 staked.
     Stake: $2.93, which is 25% of the Kelly amount.
     DraftKings has the same bet at +180.
```

- **Fair chance** is the same consensus the promotions use: the average, across the books
  that show the same line, of each book's prices with its margin removed. Your own two
  books are part of that average. A line counts only when at least four books price it.
- **Edge** is the expected profit for each dollar staked if the fair chance is right. It is
  a small estimate. Most posted prices lose money on average, so a list with nothing on it
  is the usual result, and an edge of 5% or more comes with a warning to check the price.
- **Stake** is a quarter of the Kelly amount unless `--kelly` says otherwise. It is never
  more than the maximum stake, which is 2% of the bankroll unless `--max-stake` sets it.
  Bets on one game share one maximum stake, and the stakes of a list never add up to more
  than the bankroll.
- **With bankroll rules**, the bankroll is what the rules and your bet log leave now: the
  budget, plus or minus your settled bets, less your own money on open bets. The maximum
  stake is the one in the rules. The stakes of a list also never add up to more than what
  is left before your loss limit, so the limit holds even if every bet on the list loses.
  Your own money on open bets counts toward the maximum stake on their game, so the list
  never takes a game past it. A bet logged with `--game` is matched to its game. One logged
  in your own words with `--event` names no game, so the list names it and says it is not
  counted. A bonus bet counts toward no game, because none of your money is on it. When the
  budget is spent or the loss limit is reached, the prices are still listed, with no stake
  and the reason. `--bankroll` and `--max-stake` can lower a figure for one run
  and never raise it. A rules file or a bet log that cannot be read stops the command.
- `--min-edge 2` lists only edges of 2% or more. `--markets h2h` reads only moneylines:
  each market read costs one credit, and prices are reused for ten minutes unless you
  pass `--refresh`. `--sport` reads another sport by its key at The Odds API.

The tool only reports. You place every bet yourself, and prices move, so check the price
at the book first. Bet only what you can afford to lose: 1-800-GAMBLER is free and
confidential.

## Bet log

`sports-tools bets` keeps a log of the bets you place, and reports on it. You enter each
bet yourself after placing it; the tool never reads a sportsbook account.

```bash
uv run sports-tools bets add --book fanduel --game chiefs --market spreads \
    --pick chiefs --point -6.5 --odds -110 --stake 20     # log a bet you placed
uv run sports-tools bets import ~/Documents/my-bets.csv   # or add a whole file of them
uv run sports-tools bets list                             # every bet, newest first
uv run sports-tools bets close                            # read closing prices before kickoff
uv run sports-tools bets settle 1 won                     # record how bet 1 ended
uv run sports-tools bets report                           # return and closing-line value
uv run sports-tools bets summary --year 2026              # a year's winnings and losses
uv run sports-tools bets bankroll                         # your rules, and what they allow now
```

The log is `bets.csv`, a plain CSV file that opens in a spreadsheet. It holds your real
bets, so git ignores it. [bets.example.csv](bets.example.csv) shows the columns with
made-up bets, and a file to import needs only `placed`, `book`, `event`, `market`,
`selection`, `odds` and `stake`. `--file` reads another log, and `SPORTS_TOOLS_BETS_FILE`
changes the default. A bet imported twice is added once. Git ignores only `bets.csv` and
`bankroll.toml`, so keep any other file of real bets outside the repository.

- **Adding a bet.** `--game` takes part of a team's name and looks the game up at The Odds
  API, which is free, so the bet can be given a closing price later. It finds the team's
  first listed game. When you log a bet later than you placed it, pass `--placed` and the
  day of the game, as in `--kickoff 2026-12-13`: a game that has ended is no longer
  listed, so the tool will not guess. A bet placed in play, or on a game that has ended,
  is logged with `--event`. `--event "Cowboys at Chiefs"` logs the game in your own words
  without a lookup or a key, and takes the game's start in `--kickoff`. `--market` is `h2h`
  for a moneyline, `spreads`, `totals`, or any other name, such as `parlay`. A spread or
  a total on a looked-up game needs its line in `--point`. Odds are American, and
  `--bonus-bet` marks a stake that was a bonus bet. The lookup is for the NFL unless
  `--sport` names another sport by its key at The Odds API, as in `--sport basketball_nba`.
  For a player prop, give the player's full name in `--player` and the side in `--pick`,
  as in `--market player_pass_yds --player "First Last" --pick over --point 249.5`. The
  log keeps your own words for any market but a moneyline, a spread or a total, which are
  on a team and take no player. A file to import can carry a `player` column too, and a
  log from before that column reads as it did.
- **Settling.** The result is `won`, `lost`, `push`, `void` or `cash_out`. What the bet paid
  is worked out from the odds unless `--payout` gives it, which a cash-out needs.
- **Closing-line value.** `bets close` reads the price at your own book for each open bet
  whose game kicks off within the hour, or the minutes `--within` gives, and the fair
  chance across the books at that moment. It costs one credit for each kind of market,
  reads nothing when no game is about to start, and has to be run by you before kickoff:
  The Odds API sells past prices on paid plans only. Run it again nearer kickoff and the
  later price replaces the earlier one. The report then shows how often your price beat the
  close, which says whether your picks beat the market long before the win-loss record
  means anything. Parlays, props, bets logged with `--event` and a spread or total with no
  line get no closing price.
- **Return.** Profit as a share of your own money staked on settled bets, overall and at
  each book. A bonus bet's stake is not your money, so it is not counted as staked.
- **Year-end summary.** The winnings, losses and net of the bets that settled in a year,
  overall and at each book, to keep with your tax records. It reports totals from the log
  and does not calculate tax. It is only as complete as the log, so check it against each
  book's own account history.

### Bankroll rules

Set a budget, a maximum stake and a loss limit once, in `bankroll.toml`, which git ignores
too:

```bash
cp bankroll.example.toml bankroll.toml    # then set your own three figures
uv run sports-tools bets bankroll
```

```toml
budget = 500          # the money set aside for betting
max_stake = 25        # the most to put on one bet
loss_limit = 100      # the most to lose in one loss_period
loss_period = "month" # or "week", which runs Tuesday to Monday, or "year"
```

`bets bankroll --rules` reads another rules file, and `SPORTS_TOOLS_BANKROLL_FILE` changes
the default. `since = 2026-09-01` leaves out the bets placed before the day the budget was
set.

The bankroll moves with the log: settled bets add to it or take from it, and your own
money on open bets is held back. The same open stakes count against the loss limit until
they settle. `bets bankroll` shows the most the rules allow on a new bet, which is zero
once the budget is spent or the loss limit is reached, and `bets add` says so when a stake
you logged was over the rules. `sports-tools smart-bets` takes its stakes from the same
rules and never suggests one beyond them. `sports-tools promos` does not set its stakes by
them, because a promotion's terms and a hedge's sums do, and it marks a stake or a hedge
that is over them. If gambling is a problem for you or someone you know, call
1-800-GAMBLER (1-800-426-2537).

## Backtest

`sports-tools backtest` replays past weeks to check the projections and the confidence
figures that `start-sit` shows. It projects each week from only the results before it,
deals the best-projected players into made-up leagues, runs the start/sit code on every
team and then grades each call against what the players went on to score. It reads no
league and needs no key or username unless you pass `--league`.

```bash
uv run sports-tools backtest                          # the latest season and the one before
uv run sports-tools backtest --seasons 2024 2025      # other seasons
uv run sports-tools backtest --seasons 2021 2022 2023 2024 2025 2026   # more weeks, steadier figures
uv run sports-tools backtest --league dynasty         # under one league's scoring and lineup
uv run sports-tools backtest --html reports/backtest.html   # with a calibration chart
uv run sports-tools backtest --source model           # grade the usage model in place of the baseline
uv run sports-tools backtest --compare --seasons 2020 2021 2022 2023 2024 2025 2026   # the two side by side
```

With made-up seasons, and some rows left out:

```
Backtest of the projections and the start/sit confidence
Season 2026: 17 finished weeks replayed, 476 projections graded.
Scoring: standard, with 0.5 points for each reception.
Projections: the baseline, an average of each player's recent games.
Made-up leagues: 5 a week, each of 2 teams starting QB, RB, RB, WR, WR, TE, FLEX, K with a bench of 6 (seed 1).
Spreads: the typical past miss times 1.06, the setting the weekly commands use (SPREAD_SCALE).

Start/sit calls: 1,190 graded
  Stated          Calls   Average    Right   Difference      Verdict
  60% to 70%        361     65.6%    74.0%   +8.4 ± 6.4      too cautious
  80% to 90%        227     84.1%    88.5%   +4.5 ± 4.8      in line
  All calls       1,190     71.5%    78.9%   +7.4 ± 3.6      too cautious

  Brier score: 0.169. A 50% guess on every call scores 0.250, and lower is better.
  Best-fitting spread: 0.82 times the spreads used. Anything from 0.71 to 0.96 fits these 17 weeks about as well, so the calls would have fitted better with narrower spreads. The spreads used already hold the setting of 1.06 (SPREAD_SCALE), so the setting that fits best is 0.87, and 0.75 to 1.02 would do about as well. That range is wide because the weeks are few: more seasons narrow it, and more leagues hardly do.
  Calls stated at 80% or more: across 289 calls the starter was projected 6.1 points ahead and finished 6.0 ahead (-0.1 ± 0.6), which is inside its margin, so the projected gaps held up.
  Two players in the same game: 499 calls, stated 71.7%, right 78.6% (+6.9 ± 5.6, too cautious).
  Link between two players in the same game: -0.02 ± 0.03 across 1,564 pairs who could meet in one call (teammates -0.11 and opponents +0.05). 0 is no link, and 1 is two scores that rise and fall as one. The calls use a link of 0.00 (SAME_GAME_LINK), which fits the pairs taken together but not the teammates and opponents alone, so one setting may not be enough for both.

Projections against results, for players projected for 5 points or more
  Pos   Players  Projected  Scored   Bias  Typical miss  Average miss  Within 1  Within 2
  RB        136       12.2    12.3   +0.1           4.4           3.7       62%       99%
```

- **Stated against right.** The calls are grouped by the confidence they stated. If the
  figures are sound, the calls that said 70% were right about 70% of the time. The margin
  after each difference is what chance alone would do, counting each week as one unit, and
  the verdict says whether the difference is outside it.
- **Scores.** The Brier score and the log loss put one number on all the calls, to compare
  one projection model with another. The best-fitting spread is the one multiplier on
  every +/- figure that would have made the calls fit best, with the range of multipliers
  that fit the weeks replayed about as well.
- **What the figures rest on.** Every margin and range counts a week as one unit, because
  the made-up leagues of one week share its players. So the figures rest on the finished
  weeks replayed, not on the number of calls. More `--leagues` deal the same weeks again
  and steady the figures only a little. More `--seasons` are what narrow a margin: two
  seasons are about 30 weeks, and a setting fitted on them is good to about one part in
  ten either way.
- **The spread setting.** Every +/- figure is the typical past miss times `SPREAD_SCALE`,
  a named setting in `src/sports_tools/projections/spread.py`. It is 1.06, because a run
  over the 2025 and 2026 seasons on 2026-12-10 fitted best with every spread 6% wider.
  Those two seasons are 31 weeks, which could not tell 1.06 from 1.08. The same measure
  over the 2016 to 2026 seasons, 188 weeks, came out between 1.07 and 1.08, with 1.02 to
  1.12 fitting about as well, so 1.06 stands. The backtest grades the spreads with that
  setting in them, so a range that holds 1.00 means the setting still fits. The same line
  gives the setting that would fit best and the range around it. Change `SPREAD_SCALE`
  only when it falls outside that range on a run over many seasons.
- **The gaps behind the confident calls.** A call is confident when the starter is
  projected well ahead of the other player. For the calls stated at 80% or more, the
  backtest compares that projected gap with the gap the two players finished with. When
  the starters fall short of their projections by more than the margin, the calls are
  too confident because the gaps were projected too wide, and no spread setting cures
  that: it is a matter for the projections. Over the 2016 to 2026 seasons the calls
  stated above 90% were right about 88% of the time, and this was the cause: the starter
  was projected 16 points ahead and finished 14 ahead.
- **Same game.** Two players in one game might score well or badly together, which
  would make a call between them surer or less sure than their +/- figures say. The
  confidence holds that as `SAME_GAME_LINK`, a named setting in
  `src/sports_tools/lineup/confidence.py`: 0 treats the two scores as independent, and 1
  as rising and falling as one. It is 0, because across the 2025 and 2026 seasons the
  misses of two players in the same game had nothing in common. The backtest measures
  the link from every two players in one game who could meet in a call, whichever teams
  they were dealt to, and gives it for teammates and for opponents too. The measured link
  is the figure to put in the setting after a later run. Calls between two players in the
  same game are still scored apart from the rest, but they are few, and they change with
  the teams dealt. When that line is outside its margin and the link is not, run it again
  with more `--leagues` or another `--seed` before reading much into it.
- **Projections against results.** Bias, the typical miss and how often a result fell
  inside one spread and two, by position, for players projected for `--min-points` or more.

### The baseline against the usage model

`--compare` replays the weeks twice, once with each projection source, and prints the two
side by side. It takes the same options as the rest, apart from `--source` and `--html`.
With made-up seasons, which are nothing like real ones, and some rows left out:

```
Backtest of two projection sources, side by side
Season 2026: 6 finished weeks replayed, 168 projections made by both sources.
Scoring: standard, with 0.5 points for each reception.
First source: the baseline, an average of each player's recent games.
Second source: the usage model, built from snaps, targets, carries, the matchup and team totals.

Typical miss, for players either source projected for 5 points or more
  Pos   Players  baseline     model  Difference      The model was
  RB         48      4.40     10.96  +6.55 ± 2.74    further off
  K          22      2.57      2.57  +0.00 ± 0.00    the same
  All       162      3.82      9.31  +5.49 ± 0.76    further off

Average miss and bias, for the same players
       Average miss                          Bias
  Pos    baseline     model  Difference        baseline     model
  All        3.13      7.87  +4.73 ± 0.47         +0.03     +7.56

Lineups: 60 picked by each source from the same made-up rosters
  Made-up leagues: 5 a week, each of 2 teams starting QB, RB, RB, WR, WR, TE, FLEX, K with a bench of 6 (seed 1).
  Points a lineup scored: the baseline 97.48, the model 97.48. The difference is +0.00 ± 0.00, which is inside the margin, so no difference is shown.
  The best lineup there was, picked with the results in hand, scored 101.78.

Result: the model did not beat the baseline. Its projections were further off by more than the margin, and its lineups scored no more points.
```

- **Same players, same weeks.** Only projections both sources made are scored, and a
  player counts in the tables when either source projected him for `--min-points` or
  more. A difference is the model's figure less the baseline's, so a miss below 0 is a
  closer projection.
- **Margins.** Each margin is on the difference itself, measured week by week, so it is
  much narrower than the margin on either source alone. A difference inside its margin is
  what chance alone would do.
- **Lineups.** Each week the players the two sources together rate best are dealt into
  made-up rosters. Each source picks its best lineup from the same roster, and the points
  those lineups went on to score are compared.
- **The result line.** The model beats the baseline only when its typical miss is smaller
  by more than the margin and its lineups do not score fewer points by more than theirs.
  Otherwise the line says that it did not, or that these weeks do not show it either way.
- **Which seasons.** The model's settings were fitted on the 2013 to 2019 seasons, so
  those seasons flatter it and the report says so. Replay 2020 or later to grade it
  fairly. Snap counts start in 2012, so earlier seasons run the model without them.

`--source model` prints the ordinary report for the model alone: its calibration bands,
the spread that fits its calls best and the check on the gaps behind its confident calls.

`--ppr 1` changes the points for a reception under standard scoring. `--league` takes the
scoring, the starting slots, the bench and the number of teams from one of your Sleeper
leagues; it reads that league's rules and none of its rosters. `--teams`, `--leagues` and
`--seed` change how the made-up leagues are dealt, and the same seed gives the same
results. `--first-week 4` skips the weeks with little of the season to go on.

Each run is also kept for the [web app](#web-app)'s Backtest page, which shows the last
one with its calibration chart. The runs are kept in a small SQLite file in your user data
directory, outside the repository (`SPORTS_TOOLS_DATA_DIR` moves it), and only the last 20
stay. A run with `--league` is kept too, and it names that league, as the terminal does.
A run with `--compare` prints to the terminal only and is not kept.

The first run of a season downloads nflverse's player statistics, schedules, snap counts
and table of players, and DynastyProcess's table of player ids, through `nflreadpy`, into
your user cache directory. Nothing is written to the repository unless `--html` points
there. With `--league` the page names your league, so keep it under `reports/`, which git
ignores.

What it cannot tell you: only players who went on to play are counted, so injuries and
late scratches are outside it; the leagues are made up, so your own rosters' calls can
differ; and each replayed game uses the betting line as it stood near kickoff, where the
weekly commands see an earlier one.

## Odds

`src/sports_tools/odds/` holds the three pieces that `promos`, `smart-bets`,
`bets add --game` and `bets close` stand on:

- **Odds maths.** Conversion between American and decimal prices, a book's margin and the
  fair price with the margin removed, expected value, hedges, arbitrage and Kelly staking.
  A bonus bet, which pays its profit without the stake, is handled wherever it changes the
  sum.
- **A client for [The Odds API](https://the-odds-api.com/).** It lists games for free, and
  reads prices only for the markets and the books it is asked for, because each market
  costs a credit. Prices are cached in your user cache directory for ten minutes and the
  list of games for an hour, every price carries the time the book last showed it, and the
  credits left are kept between runs.
- **The consensus fair chance.** The average, across the books that show the same line,
  of each book's prices with its margin removed, as [Promotions](#promotions) and
  [Smart bets](#smart-bets) describe.

To use the client, create a key on The Odds API's free plan, which gives 500 credits a
month, and set `ODDS_API_KEY` in `.env`. The key is sent in a request header, so it never
appears in a URL, the cache, a log or an error message. The tool only ever reads prices.
It never logs in to a sportsbook, and every bet is placed by you, by hand.

## Web app

`scripts/serve.sh` builds the web app and starts the service behind it. Open
<http://127.0.0.1:8000> in a browser on the same computer. Under WSL, a browser on Windows
usually reaches it at <http://localhost:8000>.

```bash
scripts/serve.sh              # build, then serve at http://127.0.0.1:8000
scripts/serve.sh --port 9000  # another port; every option of `sports-tools serve` works
```

It needs [Node.js](https://nodejs.org/) with npm, as well as uv: Node 22 from 22.22.2,
Node 24 from 24.15, or Node 26 or newer. The first run installs the web app's packages
into `web/node_modules`, and later runs install them again only when
`web/package-lock.json` has changed.

The pages show what the commands print. The wording and every figure come from the same
code the command line runs, so the two cannot disagree:

- **Leagues.** Every league for `SLEEPER_USERNAME`, with your team, its record, the
  lineup's summary line, how many changes it asks for, how many calls are coin flips and
  how many lineup alerts it has.
- **Alerts.** What `alerts` prints: in each league, every slot in the lineup as set that
  will not score or may not, with the bench players who could take it. An empty slot or a
  starter who is out is marked apart from a questionable one. Each league's name leads to
  its lineup.
- **Exposure.** What `exposure` prints: each game still to finish with your starters,
  your opponents' starters and your open bets on it, the players in more than one lineup
  or bet, and the bets on no one game. When the betting pages are off, the bets are left out and
  the page says so.
- **League page.** Four tabs. Lineup has the recommended lineup with a confidence for
  each call and the reasons behind it, and the bench with the chance each player outscores
  a starter. Matchup has what `matchups` prints: the chance to win the week's matchup, or
  in a playoff round over two weeks the round, as set and with the changes, the riskier or
  steadier choice, and both teams' starters with their points and spreads. Waivers has the
  waiver targets with a drop and a bid for each.
  Playoffs has what `playoffs` prints: the chance to make the playoffs while the regular
  season has games left, with each team's record, points and chances, then the chance to
  win the title and the next match on the way, and each team that can still win it with
  its chance to reach the final and to win it. It has no week picker, because it always
  looks ahead from the week it is now.
- **Promotions.** What `promos` prints: each active promotion in `promos.toml` with its
  best play, with and without a hedge.
- **Smart bets.** What `smart-bets` prints with its defaults, with the stakes held to your
  bankroll rules when your rules file exists.
- **Bets.** What `bets report`, `bets list`, `bets bankroll` and `bets summary` print, on
  three tabs: the log with its return and closing-line value, the bankroll rules and where
  they stand, and the year's record. The log can be narrowed to the open bets.
- **Review.** What `review` prints, on four tabs. Lineups has, in each league, the lineups
  you set against the best there was each week and the tool's own, with the season in a
  few sentences, the table week by week and what each lineup would have changed. Draft,
  Trades and Waivers have what `review draft`, `review trades` and `review waivers` print:
  each pick against its going rate and what was still on the board, what each side of a
  trade got, and what each pickup and drop did next. Each tab reviews the latest season
  you have leagues in, and keeps the season you pick as you change tabs. Lineups also
  reviews one finished week alone.
- **Backtest.** The last backtest run, from this page or from the command line, with its
  calibration chart and tables. "Run the backtest" runs it with the defaults, which takes
  a few minutes.
- **Settings.** Which Sleeper username the service reads, whether an Odds API key is set
  (never the key itself), the version, the sources of its data and how to install the app.
  It is read-only: settings still live in `.env`.

Under every page is the notice at the top of this README: a personal project, affiliated
with nobody, not betting advice, for people aged 21 and over, with the 1-800-GAMBLER
helpline. Its words are the service's, and a test holds them to this file's.

The leagues, alerts, league and exposure pages have a **week picker**. It lists this week
and the later weeks of the season that have games, and marks this one. The week you pick
stays in the address as you move between pages. A week that is over is not shown, because
each lineup is read as it is set now. The page links instead to that week's review, which
grades the lineup you set then, as `sports-tools review --week 8` does for week 8. A
season that is over links to the review of the whole season.

"Refresh from Sleeper" on a page asks Sleeper again instead of using the cached answers.
The first page after the service starts takes longer, because it loads past results and
measures the spread of past projections.

**Opening a page never spends credits of The Odds API.** The Promotions and Smart bets
pages show the prices last read, by either the app or the command line, for up to 24
hours, with when they were read and each price's own age. Only the "Read prices" button
reads new ones. The button says what the read costs in credits before you press it, and
prices under 10 minutes old are reused at no cost, as on the command line. Before any
prices are read, the Promotions page lists your promotions as you entered them.

The service reads your leagues, your promotions, your bet log and your bankroll rules, and
changes none of them. It cannot change a lineup, make a waiver claim, add or settle a bet
or place one: those stay with Sleeper, the `bets` commands and you. The pages load nothing
from outside the service: no fonts, scripts or logos. Besides the answers it caches in your
user cache directory, as the command line does, the only thing it writes is the backtest
runs it keeps, in the SQLite file described under [Backtest](#backtest).

**It has no login, so it listens on this computer only.** `--host 0.0.0.0` would let a
phone on the same network open it, and would let everyone else on that network read your
leagues too. The service prints a warning when asked to do that. On any address other
machines can reach, the Promotions, Smart bets and Bets pages are switched off, because
they hold your money records and can spend your credits; `--betting-on-network` switches
them on, for a network where every device is yours. A login and a hosted copy are still to
come.

### Installing it

The app can be installed, so it opens in a window of its own from the desktop or a home
screen. The Settings page has the steps for each kind of device, and a button where the
browser offers one. Chrome and Edge make no offer on a device where the app is installed
already, and the page then says so.

- **On this computer** it installs from `http://localhost:8000` as it is, in Chrome or Edge:
  from the install icon in the address bar, or from the menu, under Cast, save, and share
  in Chrome and under Apps in Edge.
- **On a phone** a browser installs an app only over https, with a certificate the phone
  trusts, so it takes the steps under [On a phone](#on-a-phone). Over plain http a phone
  only gets a shortcut that opens in the browser.

The installed app still needs the service running on your computer to show anything new.
It keeps its own pages, so it opens without the service, but it never keeps an answer.

#### On a phone

These steps were tried on 2026-12-11 with an Android phone in Chrome, and with the service
under WSL on Windows. The iPhone steps have not been tried yet.

The service has no login yet ([#68](https://github.com/JustinGOrefice/Sports-Tools/issues/68)),
so while it listens on your network, every device there can read your leagues. Do this
only on a home network where you trust every device, and stop the service when you are
done.

1. **Find this computer's address on your home network.** On Windows, run `ipconfig` and
   take the IPv4 Address of the Wi-Fi or Ethernet adapter, such as `192.168.1.20`. Under
   WSL it is still Windows' address, because that is the one the phone reaches. The
   certificate is good for that address only, so reserve it in your router's settings,
   often called a DHCP reservation, to keep it from changing.

2. **Make the certificate.**

   ```bash
   scripts/phone-cert.sh 192.168.1.20
   ```

   It writes a certificate authority for the phone to trust, and the service's certificate
   and key, to `~/.config/sports-tools/tls`. An authority on a phone can vouch for any site
   the phone visits. This one's name constraints let it vouch for your computer's address
   and for no other address or site name. The script also deletes its key once the
   service's certificate is signed, so nothing more can be signed with it, even by someone
   who copies the files.
   The certificates last a year. After that, or for a new address, delete the three files
   and run it again.

3. **Start the service on the network.** Stop it with Ctrl+C when you are done.

   ```bash
   scripts/serve.sh --host 0.0.0.0 --port 8443 \
     --tls-cert ~/.config/sports-tools/tls/server.pem \
     --tls-key ~/.config/sports-tools/tls/server-key.pem
   ```

   Add `--betting-on-network` for the Promotions, Smart bets and Bets pages, only on a
   network where every device is yours.

4. **Under WSL, pass the port on from Windows.** WSL has an address of its own, which the
   phone cannot reach. In PowerShell, run as administrator:

   ```powershell
   $wsl = (wsl hostname -I).Trim().Split()[0]
   netsh interface portproxy add v4tov4 listenaddress=192.168.1.20 listenport=8443 connectaddress=$wsl connectport=8443
   New-NetFirewallRule -DisplayName "Sports Tools 8443" -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow -Profile Private
   ```

   The rule opens the port only on a network Windows counts as private. If your home
   Wi-Fi is set to public, change it in Windows' network settings. WSL's address changes
   when WSL or Windows restarts, so after a restart run the first two lines again, with
   `set` in place of `add`. On a computer that runs the service without WSL, skip this
   step, though its firewall may still need port 8443 open.

5. **Check it from the computer.** From WSL,

   ```bash
   curl --cacert ~/.config/sports-tools/tls/sports-tools-ca.crt https://192.168.1.20:8443/api/health
   ```

   answers `{"status":"ok",...}`, and in PowerShell `Test-NetConnection 192.168.1.20 -Port 8443`
   says `TcpTestSucceeded : True`.

6. **Trust the authority on the phone.** Send `sports-tools-ca.crt` to the phone, by
   Google Drive or email. It holds no secret: without its key it cannot sign anything.
   - **Android:** search Settings for "CA certificate", tap Install a certificate, then
     CA certificate, then Install anyway, and pick the file. The menus differ a little
     between phone makers.
   - **iPhone:** open the file to download it as a profile. Install it under Settings,
     General, VPN & Device Management, then turn on full trust for it under Settings,
     General, About, Certificate Trust Settings.

7. **Open it on the phone and install it.** Go to `https://192.168.1.20:8443`.
   - **Android, in Chrome:** Chrome may ask for permission to find and connect to nearby
     devices, which newer versions of Android need before an app can reach another device
     on your network. Allow it. On the phone this was tried on, the page showed as not
     secure until it was allowed. If you dismissed the request, the permission is in the
     phone's settings for Chrome. Then tap the menu (⋮) and Install app.
   - **iPhone, in Safari:** tap Share, then Add to Home Screen.

   The installed app opens in a window of its own, and its Settings page says "Installed on
   this device".

To undo it all, remove the authority from the phone: on Android under Settings, User
credentials (search for it), and on an iPhone by removing the profile under VPN & Device
Management. Then delete `~/.config/sports-tools/tls`, and under WSL run in PowerShell as
administrator:

```powershell
netsh interface portproxy delete v4tov4 listenaddress=192.168.1.20 listenport=8443
Remove-NetFirewallRule -DisplayName "Sports Tools 8443"
```

### The service

The service is a [FastAPI](https://fastapi.tiangolo.com/) app in `src/sports_tools/api/`,
and `uv run sports-tools serve` runs it without building anything. Its answers are JSON
under `/api`, described at `/api/openapi.json`:

| Path | What it answers |
|------|-----------------|
| `/api/health` | That the service is up, and its version |
| `/api/settings` | The settings page |
| `/api/notice` | The notice under every page |
| `/api/overview` | The Leagues page |
| `/api/alerts` | What needs fixing in each league's lineup |
| `/api/leagues/{league_id}/lineup` | One league's recommended lineup |
| `/api/leagues/{league_id}/matchup` | The chance to win one league's matchup |
| `/api/leagues/{league_id}/waivers` | One league's waiver targets |
| `/api/leagues/{league_id}/playoffs` | The chance to make one league's playoffs and to win its title |
| `/api/exposure` | What rides on each game, across leagues and open bets |
| `/api/review` | The lineups you set in a season, against the best and the tool's own |
| `/api/review/draft` | The picks your teams made in a season's drafts |
| `/api/review/trades` | What each side of your teams' trades got afterwards |
| `/api/review/waivers` | What the players your teams picked up and dropped did next |
| `/api/promos` | The promotions, from the prices last read |
| `/api/smart-bets` | The smart bets, from the prices last read |
| `/api/bets` | The bet log's report and every bet |
| `/api/bets/bankroll` | The bankroll rules and where they stand |
| `/api/bets/summary` | The year's record; `?year=2025` for another year |
| `/api/backtest` | The last backtest run, and whether one is running |

The Leagues page, the alerts, the exposure and a league's lineup, matchup and waivers
take `?week=15` for a later week, and answer 404 for a week that is over, with a `review`
link to that week's review; the playoffs always look ahead from the week it is now. The
reviews take `?season=2025` for another season, and the lineups' `?week=8` for one
finished week alone. Each of them takes `?refresh=true` to skip the cache.

Three more paths do something, and answer only a `POST` from the app itself:
`/api/promos/prices` and `/api/smart-bets/prices` read prices, and `/api/backtest/run` runs
the backtest. Each needs the header `X-Sports-Tools: 1`, which another website cannot send
through your browser.

The front end is React and TypeScript in `web/`, built by Vite. To work on it, run the
service and Vite's dev server side by side. The dev server reloads on each change and
passes `/api` to the service:

```bash
uv run sports-tools serve      # the service, on port 8000
npm --prefix web run dev       # the pages, at the address it prints
```

## Development

```bash
uv run pre-commit install     # once per clone: hooks run on commit and push
uv run pre-commit run --all-files

uv run ruff check --fix && uv run ruff format
uv run mypy
uv run pytest                 # fails below 80% coverage
uv run pytest -m integration --no-cov   # the tests that call Sleeper, nflverse and The Odds API

npm --prefix web ci           # once, and after web/package-lock.json changes
npm --prefix web run lint     # oxlint, with typescript-eslint's strict type-checked rules
npm --prefix web run typecheck
npm --prefix web test         # vitest
npm --prefix web run build    # type check, then write web/dist
```

Tests run against synthetic data in Sleeper's, nflverse's and The Odds API's formats. Real
league data and provider responses are never committed. The web app's tests run against a
made-up league too, and never reach the service. The integration tests are skipped
unless asked for. The ones for The Odds API are also skipped without `ODDS_API_KEY`, and
one of them costs one credit.

Every check runs again in CI, which also audits the locked dependencies of both the Python
package and the web app, and reviews the dependencies a pull request adds. CodeQL scans
each pull request, and a ruleset blocks the merge while it reports a warning or a security
alert of medium or higher. `main` is protected: changes go through a pull request, the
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
  projections/      past results from nflverse, the baseline, the usage model and the spread
  lineup/           the lineup optimizer, the confidence in each call, the report, the
                    alerts on the lineup as it is set, the chance to win the matchup, the
                    chance to make the playoffs and the chance to win the title
  waivers/          the free-agent pool, the ranked targets with drops and bids
  exposure/         what rides on each game across the leagues and the open bets
  review/           past weeks' lineups against the best there were and the tool's own,
                    the draft's picks against the going rate, the trades and the waiver
                    moves, the `review` command, and the layout and HTML pages that the
                    web app and `review --html` share
  odds/             odds maths, the client for The Odds API, the consensus fair chance and
                    the NFL's team names
  promos/           promotion types, their valuation, the best-play search and the report
  smart_bets/       the prices that beat the fair price, their stakes and the list
  bets/             the bet log, closing-line value, bankroll rules and the year-end summary
  backtest/         past weeks replayed to grade the projections, the confidence figures and one
                    projection source against another
  api/              the FastAPI service behind the web app, and the `serve` command
  weekly.py         one week's lineup, waiver, alert, matchup, playoff and exposure work,
                    shared by the CLI and the service
  betting.py        the promotions and smart bets work, shared the same way
  store.py          the SQLite file that keeps backtest runs for the web app
  outline.py        a report's indented lines as an outline, for the web app and the HTML
                    pages
  cli.py            the command line
  config.py         the settings, read from the environment and `.env`
web/                the web app: React and TypeScript, built by Vite
tests/              pytest tests
scripts/            `serve.sh`, which builds and runs the web app, `phone-cert.sh`, which
                    makes the certificate a phone needs to install it, and
                    `github-setup.sh`, which applies the repository's settings and rulesets
.github/            CI workflows, Dependabot, issue and PR templates, rulesets
```

## License

[MIT](LICENSE)
