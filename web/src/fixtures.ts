// Made-up answers in the service's shapes, for the tests. Nothing here is a real league,
// team or player.

import type {
  AlertsPage,
  BacktestPage,
  BankrollPage,
  BetsPage,
  ExposurePage,
  Item,
  LineupPage,
  MatchupPage,
  Notice,
  PlayoffsPage,
  Overview,
  Player,
  PromosPage,
  ReviewPage,
  RosterReviewPage,
  Settings,
  SmartBetsPage,
  SummaryPage,
  WaiversPage,
} from "./types";

export function player(name: string, fields: Partial<Player> = {}): Player {
  return {
    player_id: name.toLowerCase().replace(" ", "-"),
    name,
    position: "WR",
    team: "MIA",
    injury_status: null,
    points: 12.34,
    spread: 5.67,
    game: "BUF",
    kickoff: "2026-12-20T18:00:00Z",
    bye: false,
    ...fields,
  };
}

const league = {
  league_id: "800000000000000001",
  name: "Synthetic League",
  season: "2026",
  team_name: "Synthetic Squad",
  record: "8-5-1",
};

/** The weeks the made-up season has games in, and the week it is now. */
const weeks = {
  weeks: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18],
  current_week: 15,
};

const noTeam = {
  league_id: "800000000000000002",
  name: "Commissioner Only",
  season: "2026",
  team_name: null,
  record: null,
};

export const overview: Overview = {
  user: "Test Manager",
  season: 2026,
  week: 15,
  ...weeks,
  generated: "2026-12-17T12:00:00Z",
  teams: [
    {
      league,
      summary: "Projected points: 61.0 now, 66.6 with these changes (+5.6).",
      recommended_points: 66.6,
      changes: 1,
      coin_flips: 2,
      alerts: 1,
    },
    {
      league: noTeam,
      summary: null,
      recommended_points: null,
      changes: 0,
      coin_flips: 0,
      alerts: 0,
    },
  ],
};

const quarterback = player("Quinn Backer", { position: "QB", team: "KC", game: "DAL" });
const flex = player("Flex Option", { team: "GB", game: "@DET", injury_status: "Questionable" });
const tightEnd = player("Tad Ender", { position: "TE", team: "DET", game: "GB", points: 9.6 });

export const lineupPage: LineupPage = {
  league,
  season: 2026,
  week: 15,
  ...weeks,
  generated: "2026-12-17T12:00:00Z",
  lineup: {
    current_points: 61.0,
    recommended_points: 66.6,
    gain: 5.6,
    summary: "Projected points: 61.0 now, 66.6 with these changes (+5.6).",
    changes: [
      {
        text: "Start Flex Option (WR, GB) [Questionable] at FLEX, which is empty now (+5.6)",
        room: [],
      },
    ],
    calls: [
      {
        slot: "QB",
        player: quarterback,
        was: quarterback,
        alternative: tightEnd,
        confidence: 0.83,
        confidence_text: "83%",
        coin_flip: false,
        changed: false,
        locked: false,
        reasons: ["Projected for 12.3 points, 2.7 more than Tad Ender."],
      },
      {
        slot: "FLEX",
        player: flex,
        was: null,
        alternative: tightEnd,
        confidence: 0.52,
        confidence_text: "52%",
        coin_flip: true,
        changed: true,
        locked: false,
        reasons: ["Listed as questionable. Check before kickoff."],
      },
      {
        slot: "FLEX",
        player: player("Early Starter", { points: null, spread: null }),
        was: null,
        alternative: null,
        confidence: null,
        confidence_text: "",
        coin_flip: false,
        changed: false,
        locked: true,
        reasons: [],
      },
      {
        slot: "K",
        player: null,
        was: null,
        alternative: null,
        confidence: null,
        confidence_text: "",
        coin_flip: false,
        changed: false,
        locked: false,
        reasons: ["Nobody on the bench can fill this slot."],
      },
    ],
    bench: [
      {
        player: tightEnd,
        instead_of: flex,
        chance: 0.48,
        verdict: "48% to outscore Flex Option, a coin flip",
        coin_flip: true,
        reasons: [],
      },
      {
        player: player("Idle Runner", { position: "RB", team: "SEA", game: "bye", bye: true }),
        instead_of: null,
        chance: null,
        verdict: "",
        coin_flip: false,
        reasons: ["On a bye."],
      },
    ],
  },
  notes: [
    "A call within 5 percentage points of 50% is a coin flip.",
    "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

export const waiversPage: WaiversPage = {
  league,
  season: 2026,
  week: 15,
  ...weeks,
  waivers: {
    heading: "Waiver targets for weeks 15 to 17",
    targets: [
      {
        player: player("Wire Wonder", { team: "DET", game: "GB" }),
        drop: tightEnd,
        gain: 15.04,
        chance: 0.999,
        chance_text: ">99%",
        trending: false,
        reasons: ["Suggested bid: $25 of the $63 you have left."],
      },
      {
        player: player("Spare Back", { position: "RB", team: "GB", game: "@DET" }),
        drop: null,
        gain: 7.08,
        chance: 0.91,
        chance_text: "91%",
        trending: true,
        reasons: ["Trending on Sleeper: added 2,600 times in the last 24 hours."],
      },
    ],
    no_move: null,
    keeper_note: "This is a keeper or dynasty league.",
    watched: [
      {
        player: player("New Signing", { position: "RB", team: "KC", points: null, spread: null }),
        note: "700 adds in the last 24 hours. He has no projection.",
      },
    ],
  },
  notes: ["Trending adds: Sleeper."],
};

export const noMovePage: WaiversPage = {
  ...waiversPage,
  waivers: {
    heading: "Waiver targets for week 17",
    targets: [],
    no_move: "No move this week: nobody available clearly beats your bench.",
    keeper_note: null,
    watched: [],
  },
};

export const matchupPage: MatchupPage = {
  league,
  season: 2026,
  week: 15,
  ...weeks,
  generated: "2026-12-19T15:00:00Z",
  matchup: {
    opponent: "Rival Squad",
    headline: [
      "Chance to win: 20% with your lineup as set, 35% with the start/sit changes.",
      "Projected score: 51.3 ± 15.5 as set and 60.7 ± 17.0 with the changes, against 69.6 ± 15.5.",
    ],
    chance: 0.202,
    chance_text: "20%",
    recommended_chance: 0.349,
    recommended_chance_text: "35%",
    changes: [
      {
        text: "Start Spare Back (RB, KC) at FLEX in place of Hurt Runner (RB, SEA) [Out] (+9.4)",
        room: [],
      },
    ],
    risk: [
      "No bench player raises the chance to win by 0.5 percentage points or more, so the " +
        "lineup with the most expected points also gives the best chance.",
    ],
    mine: {
      team_name: "Synthetic Squad",
      title: "Your starters as set",
      points: 51.3,
      spread: 15.5,
      starters: [
        {
          slot: "QB",
          player: player("Quinn Backer", {
            position: "QB",
            team: "KC",
            game: "DAL",
            points: 19.6,
            spread: 8.3,
          }),
          points: 19.6,
          spread: 8.3,
          label: "",
        },
        {
          slot: "FLEX",
          player: player("Hurt Runner", {
            position: "RB",
            team: "SEA",
            game: "NYJ",
            injury_status: "Out",
          }),
          points: 0,
          spread: null,
          label: "ruled out",
        },
        { slot: "SUPER_FLEX", player: null, points: 0, spread: null, label: "" },
      ],
    },
    theirs: {
      team_name: "Rival Squad",
      title: "Starters for Rival Squad",
      points: 69.6,
      spread: 15.5,
      starters: [
        {
          slot: "FLEX",
          player: player("Early Bird", { team: "NE", game: "MIN" }),
          points: 17.4,
          spread: null,
          label: "scored",
        },
        {
          slot: "WR",
          player: player("Late Show", { team: "MIA", game: "@BUF" }),
          points: 11.8,
          spread: 3.5,
          label: "4.2 so far, game on",
        },
      ],
    },
    cautions: [
      "Games on now, counted at the points so far and the share of each projection for the " +
        "time left, which is rough: Late Show (WR, MIA). Run this again once they end.",
    ],
  },
  skipped: null,
  notes: [
    "Your opponent's lineup counts as it is set now.",
    "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

export const playoffsPage: PlayoffsPage = {
  league,
  season: 2026,
  week: 15,
  generated: "2026-12-19T15:00:00Z",
  race: null,
  race_skipped: null,
  playoffs: {
    headline: [
      "Chance to win the title: 18%. Chance to reach the final: 41%.",
      "Next: round 2, in week 16, against Rival Squad (56%) or Third Team (44%). Chance to win " +
        "it: 41%.",
    ],
    table_lead:
      "Each team that can still win it, with its chance to reach the final and to win it:",
    table: {
      header: ["Team", "Final", "Title"],
      rows: [
        ["Top Seed", "62%", "34%"],
        ["Fourth Team", "38%", "19%"],
        ["Synthetic Squad (you)", "41%", "18%"],
        ["Rival Squad", "33%", "16%"],
        ["Third Team", "26%", "13%"],
      ],
    },
    cautions: ["A round over two weeks goes to the team that scores more over both of them."],
  },
  skipped: null,
  notes: [
    "The chance to win the title follows each team through the bracket.",
    "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

export const notice: Notice = {
  lines: [
    "This is a made-up project. It is not affiliated with anyone.",
    "For people aged 21 and over. Call 1-800-GAMBLER.",
  ],
};

export const settings: Settings = {
  version: "0.1.0",
  sleeper_username: "test_manager",
  odds_api_key_set: false,
  credits: ["Leagues, rosters and trending adds: Sleeper."],
};

/** A line of a report with the lines under it, each of which may have lines of its own. */
export function item(text: string, ...items: (string | Item)[]): Item {
  return {
    text,
    items: items.map((under) => (typeof under === "string" ? item(under) : under)),
  };
}

const HELPLINE = "Bet only what you can afford to lose. Free, confidential help: 1-800-GAMBLER.";

/** The promotions page as it opens: nothing has read a price yet. */
export const promosUnread: PromosPage = {
  heading: "Promotions",
  promotions: [
    item(
      "Sunday boost: FanDuel 50% profit boost, stake up to $25.00",
      "Expires Sun Dec 20, 1:00 PM EST",
      "Limits: odds of -200 or longer",
    ),
  ],
  remarks: [],
  notes: ["Each promotion's own terms apply, and the tool checks only the limits entered with it."],
  prices: {
    read: false,
    lines: [
      "No prices have been read yet.",
      "Reading them costs 20 of this month's credits at The Odds API.",
    ],
    can_read: true,
    credits: 20,
  },
};

/** The same page once the button has read prices. */
export const promosRead: PromosPage = {
  heading: "Promotions at Thu Dec 17, 7:00 AM EST",
  promotions: [
    item(
      "Sunday boost: FanDuel 50% profit boost, stake up to $25.00",
      "Expires Sun Dec 20, 1:00 PM EST",
      item(
        "Best play:",
        item(
          "Dallas Cowboys moneyline +150 at FanDuel",
          "Kansas City Chiefs at Dallas Cowboys, Sun Dec 20, 1:00 PM EST",
          "Fair chance 41.2% from 6 books. Price seen 2 min ago.",
        ),
        "Stake: $25.00",
        "Expected value: $4.10",
      ),
      item("With a hedge, on the same bet:", "Hedge: $31.25 on Kansas City Chiefs moneyline -160 at DraftKings. Price seen 2 min ago."),
    ),
    item("Parlay cover: DraftKings insurance on a parlay of 3 legs", "No hedge is worked out for a parlay."),
  ],
  remarks: ["1 promotion has expired and is left out."],
  notes: [
    "Expected value is the average profit in dollars if the same bet were made many times.",
    "Every bet is placed by you, by hand, in your own account, while in Pennsylvania.",
  ],
  prices: {
    read: true,
    lines: ["Prices read 2 min ago.", "The Odds API: 480 credits left this month."],
    can_read: true,
    credits: 0,
  },
};

export const smartBetsUnread: SmartBetsPage = {
  heading: "Smart bets",
  summary: [],
  bets: [],
  notes: [
    "The edges are small estimates. Most posted prices lose money on average, and a list with nothing on it is the usual result.",
    HELPLINE,
  ],
  prices: {
    read: false,
    lines: ["No prices have been read yet.", "Reading them costs 1 of this month's credits."],
    can_read: true,
    credits: 1,
  },
};

export const smartBetsRead: SmartBetsPage = {
  heading: "Smart bets at Thu Dec 17, 7:00 AM EST",
  summary: [
    "1 price at FanDuel and DraftKings beats the fair price by 2% or more, in 2 upcoming games.",
    "Stakes are 25% of the Kelly amount on a bankroll of $500.00, with at most $25.00 on one game. Together they come to $6.20.",
  ],
  bets: [
    item(
      "1. Dallas Cowboys +3.5 -105 at DraftKings",
      "Kansas City Chiefs at Dallas Cowboys, Sun Dec 20, 1:00 PM EST",
      "Fair chance 53.9% from 8 books, which is a fair price of -117. Price seen 3 min ago.",
      "Estimated edge: 5.2%, or $5.20 for each $100 staked.",
      "Stake: $6.20, which is 25% of the Kelly amount.",
    ),
  ],
  notes: [
    "Every bet is placed by you, by hand, in your own account, while in Pennsylvania.",
    HELPLINE,
  ],
  prices: {
    read: true,
    lines: ["Prices read 3 min ago.", "The Odds API: 479 credits left this month."],
    can_read: true,
    credits: 0,
  },
};

export const betsPage: BetsPage = {
  heading: "Bet log: 3 bets",
  notice: null,
  sections: [
    item("Results", "2 settled: 1 won, 1 lost", "Staked $30.00, returned $34.50, profit $4.50"),
    item("Closing-line value", "1 of 2 beat the closing price"),
  ],
  open: "1 bet is open, with $10.00 at stake.",
  bets: [
    {
      id: 3,
      open: true,
      item: item("3. Dallas Cowboys +3.5 -105 at DraftKings", "Placed Thu Dec 17. Stake $10.00. Open."),
    },
    {
      id: 2,
      open: false,
      item: item("2. Over 44.5 -110 at FanDuel", "Placed Sun Dec 13. Stake $20.00. Lost."),
    },
    {
      id: 1,
      open: false,
      item: item("1. Green Bay Packers moneyline +130 at FanDuel", "Placed Sun Dec 6. Stake $10.00. Won $13.00."),
    },
  ],
  notes: ["Closing-line value compares the price you took with the last price before kickoff.", HELPLINE],
};

export const noBetsPage: BetsPage = {
  heading: "Bet log",
  notice: "There is no bet log yet. Add your first bet with `sports-tools bets add`.",
  sections: [],
  open: null,
  bets: [],
  notes: [HELPLINE],
};

export const bankrollPage: BankrollPage = {
  notice: null,
  sections: [
    item("Bankroll", "Started the month at $500.00", "Now $504.50"),
    item("Limits", "Loss limit: $100.00 a month, $100.00 left", "Maximum stake: $25.00"),
  ],
  notes: [HELPLINE],
};

export const noBankrollPage: BankrollPage = {
  notice: "There is no bankroll file yet. Copy bankroll.example.toml to bankroll.toml to set your rules.",
  sections: [],
  notes: [HELPLINE],
};

export const summaryPage: SummaryPage = {
  year: 2026,
  years: [2025, 2026],
  title: ["Betting results for 2026", "Made-up figures for your own records, not tax advice."],
  sections: [
    item("Totals", "3 bets settled", "Net result: $4.50"),
    item("By book", item("FanDuel", "2 bets, net -$7.00"), item("DraftKings", "1 bet, net $11.50")),
  ],
  remarks: ["1 bet is still open and is not counted."],
  notes: [HELPLINE],
};

export const backtestPage: BacktestPage = {
  run: {
    generated: "2026-12-17T12:00:00Z",
    source: "the app",
    title: "Backtest of the start/sit calls",
    setup: ["Seasons 2024 to 2025, 20 made-up leagues of 12 teams.", "Scoring: half-point PPR."],
    calls_title: "Start/sit calls: 4,321 graded",
    bands: {
      header: ["Stated", "Calls", "Average stated", "Right", "Difference", "Verdict"],
      rows: [
        ["50% to 60%", "2,000", "55.1%", "54.0%", "-1.1 points", "calibrated"],
        ["90% to 100%", "321", "94.0%", "88.0%", "-6.0 points", "too confident"],
        ["All calls", "4,321", "63.2%", "62.5%", "-0.7 points", "calibrated"],
      ],
    },
    chart: [
      { label: "50% to 60%", stated: 0.551, right: 0.54, margin: 0.022 },
      { label: "90% to 100%", stated: 0.94, right: 0.88, margin: null },
    ],
    chart_note: "Each dot is one band of calls, with a bar for its margin of error.",
    scores: ["Brier score: 0.231 (0.250 is a coin flip).", "A line the app has not seen before."],
    accuracy_title: "Projection accuracy: 9,876 player weeks",
    accuracy: {
      header: ["Position", "Players", "Projected", "Scored", "Bias"],
      rows: [
        ["QB", "1,200", "16.1", "15.8", "+0.3"],
        ["RB", "3,000", "9.4", "9.9", "-0.5"],
      ],
    },
    accuracy_note: "Points are fantasy points.",
    notes: ["A backtest grades the past. It does not promise the future."],
  },
  running: false,
  how: [
    "The backtest replays past seasons and grades the calls the tool would have made.",
    "A run reads no league of yours and spends no credits. For other seasons, run " +
      "`sports-tools backtest` with its options.",
  ],
};

export const noBacktestPage: BacktestPage = { run: null, running: false, how: backtestPage.how };

/** What rides on each game in the made-up week: one game, one player twice, one bet apart. */
export const exposurePage: ExposurePage = {
  season: 2026,
  week: 15,
  ...weeks,
  generated: "2026-12-17T12:00:00Z",
  heading:
    "Exposure in week 15 of 2026: what rides on each game, as the lineups are set and the " +
    "bets stand",
  remarks: ["Open bets: 2, with $30.00 of your own money on them."],
  sections: [
    {
      title: "Games still to finish",
      items: [
        item(
          "DAL at KC, Sun Dec 20, 1:00 PM EST",
          item(
            "For you: 37.5 points to come",
            "Quinn Backer (QB, KC): 19.5 in Synthetic League and 18.0 in Second League",
          ),
          item("Against you: 12.0 points to come", "Rival Back (RB, KC): 12.0 in Synthetic League"),
          item(
            "Open bets: $20.00 of your own money, to win $18.18",
            "#1 Kansas City Chiefs -3.5 -110 at FanDuel, $20.00",
          ),
        ),
        item(
          "BUF at MIA, on now",
          item(
            "For you: 7.5 points to come",
            "Late Show (WR, MIA): 4.2 scored and 7.5 to come in Synthetic League",
          ),
        ),
      ],
    },
    {
      title: "Players in more than one lineup or bet",
      items: [
        item(
          "Quinn Backer (QB, KC): for you in Synthetic League (19.5) and Second League (18.0)",
        ),
      ],
    },
    {
      title: "Open bets on no game above",
      items: [
        item(
          "#2 open: Chiefs ML + Bills ML (parlay) +250 at DraftKings, $10.00",
          "Parlay: Chiefs and Bills. Placed Thu Dec 17, 7:00 AM EST.",
        ),
      ],
    },
    {
      title: "Leagues left out",
      items: [item("Commissioner Only: You have no team in this league.")],
    },
  ],
  notes: [
    "Your lineups and your opponents' count as they are set now. `start-sit` may change yours.",
    "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

/** The made-up week's alerts: a slot nobody starts in, a starter who may sit, a league skipped. */
export const alertsPage: AlertsPage = {
  season: 2026,
  week: 15,
  ...weeks,
  generated: "2026-12-17T12:00:00Z",
  heading: "Lineup alerts for week 15 of 2026: 2 to look at",
  teams: [
    {
      league,
      alerts: [
        {
          slot: "FLEX",
          certain: true,
          message: "Nobody starts here.",
          remedy: "You could start: Tad Ender (TE, DET), Last Man (WR, DAL).",
        },
        {
          slot: "WR",
          certain: false,
          message:
            "Flex Option is listed Questionable: check that he is active before kickoff. His " +
            "game kicks off Sun Dec 20, 1:00 PM EST.",
          remedy: "If he sits, you could start: Last Man (WR, DAL).",
        },
      ],
      remark: null,
    },
    { league: noTeam, alerts: [], remark: "You have no team in this league." },
  ],
  notes: [
    "Injury statuses come from Sleeper's player list as of Thu Dec 17, 7:00 AM EST. It is " +
      "fetched at most once a day, as Sleeper asks, so check the latest news before kickoff.",
    "A starter whose game has kicked off is locked, so he is not checked.",
    "`sports-tools start-sit` says which bench player to start, from the projections.",
    "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

/** The made-up league a week before its playoffs, with the user's team outside the bracket. */
export const racePage: PlayoffsPage = {
  ...playoffsPage,
  week: 14,
  race: {
    headline: [
      "Chance to make the playoffs: 49%. Chance of a first-round bye: 2%.",
      "3 of 8 teams make it, after the games of week 14.",
    ],
    table_lead: "Each team's record and points, with its chance to make the playoffs and of a bye:",
    table: {
      header: ["Team", "Record", "Points", "Playoffs", "Bye"],
      rows: [
        ["Top Seed", "10-3", "1548.90", "100%", "90%"],
        ["Rival Squad", "8-5", "1466.68", "81%", "8%"],
        ["Third Team", "7-6", "1398.28", "70%", "0%"],
        ["Synthetic Squad (you)", "7-5-1", "1326.40", "49%", "2%"],
        ["Fifth Team", "6-7", "1300.00", "<1%", "0%"],
        ["Sixth Team", "5-8", "1250.00", "0%", "0%"],
        ["Seventh Team", "4-9", "1200.00", "0%", "0%"],
        ["Eighth Team", "2-11", "1100.00", "0%", "0%"],
      ],
    },
  },
  playoffs: {
    headline: ["Chance to win the title: 9%. Chance to reach the final: 21%."],
    table_lead: "Each team that can still win it, with its chance to reach the final and to win it:",
    table: {
      header: ["Team", "Final", "Title"],
      rows: [
        ["Top Seed", "74%", "45%"],
        ["Rival Squad", "52%", "28%"],
        ["Third Team", "37%", "15%"],
        ["Synthetic Squad (you)", "21%", "9%"],
        ["Fifth Team", "16%", "3%"],
      ],
    },
    cautions: [
      "The playoffs start in week 15. The chance to win the title takes in every bracket the " +
        "games before then may seed, each as often as the runs of those games seed it.",
    ],
  },
  skipped: null,
};

/** The review of the lineups set in 2026, with an earlier season to choose. */
export const reviewPage: ReviewPage = {
  season: 2026,
  seasons: [2026, 2025],
  finished: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14],
  week: null,
  title: "Review of the lineups you set in weeks 1 to 14 of 2026",
  source: "Projections: the baseline, an average of each player's recent games.",
  teams: [
    {
      league: {
        league_id: "800000000000000001",
        name: "Synthetic League",
        season: "2026",
        team_name: "Synthetic Squad",
        record: "8-5-1",
      },
      skipped: null,
      summary: [
        item("2 weeks reviewed, from week 5 to week 13."),
        item(
          "The tool's lineups would have scored 134.92, which is 8.50 more than yours. " +
            "That difference is made of:",
          "+8.50 from 1 call between two players who both played.",
        ),
        item("Record: 1-1 as played."),
      ],
      table: {
        header: ["Week", "Yours", "Best", "On bench", "Tool", "Tool - yours", "Result"],
        rows: [
          ["5", "59.00", "71.60", "12.60", "67.50", "+8.50", "Lost 59.00 to 60.00"],
          ["13", "67.42", "67.42", "0.00", "67.42", "+0.00", "Won 67.42 to 50.00"],
        ],
      },
      weeks: [
        item(
          "Week 5",
          item(
            "The tool would have started",
            "Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50. It stated 55%.",
          ),
        ),
        item("Week 13: you set the best lineup there was, and the tool would have set the same one."),
      ],
    },
    {
      league: {
        league_id: "800000000000000002",
        name: "Commissioner Only",
        season: "2026",
        team_name: null,
        record: null,
      },
      skipped: "You have no team in this league.",
      summary: [],
      table: { header: [], rows: [] },
      weeks: [],
    },
  ],
  message: null,
  notes: [
    "A stated percentage is the probability the tool gave that its pick would outscore yours. " +
      "One season of calls is too few to judge those figures by: `sports-tools backtest` " +
      "checks them on many more.",
    "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

const SYNTHETIC = {
  league_id: "800000000000000001",
  name: "Synthetic League",
  season: "2026",
  team_name: "Synthetic Squad",
  record: "8-5-1",
};

const NOT_YOURS = {
  league_id: "800000000000000002",
  name: "Commissioner Only",
  season: "2026",
  team_name: null,
  record: null,
};

const TRADE_COLUMNS = ["Player", "In the lineup", "Weeks started", "Since the trade"];

/** The review of the trades made in 2026. */
export const tradesReview: RosterReviewPage = {
  season: 2026,
  seasons: [2026, 2025],
  title: "Review of your teams' trades in 2026",
  graded: "Graded on weeks 1 to 14.",
  teams: [
    {
      league: SYNTHETIC,
      skipped: null,
      summary: [
        "Your team made 1 trade. The players you got scored 24.00 points in your lineup, and " +
          "the players you gave up 28.00 in the lineups of the teams that got them: -4.00 " +
          "against you.",
      ],
      sections: [
        {
          heading: "Week 1 trade with Rival Manager, graded on weeks 1 to 14.",
          lines: [
            "You got 24.00 points in your lineup from it, and Rival Manager got 28.00 in theirs " +
              "from the players you gave up: -4.00 against you.",
          ],
          tables: [
            {
              title: "You got",
              header: TRADE_COLUMNS,
              rows: [["Wire Wonder (WR)", "24.00", "2 of 14", "266.00"]],
              note: null,
            },
            {
              title: "You gave up",
              header: TRADE_COLUMNS,
              rows: [["Last Man (WR)", "28.00", "14 of 14", "28.00"]],
              note: null,
            },
          ],
          after: ["You sent $10 of waiver budget to Rival Manager."],
        },
      ],
      closing: [],
    },
    { league: NOT_YOURS, skipped: "You have no team in this league.", summary: [], sections: [], closing: [] },
  ],
  message: null,
  notes: [
    "Both measures are results. The tool gave no advice on the trade, so it has nothing of " +
      "its own to compare.",
    "Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess.",
  ],
};

const PICK_COLUMNS = [
  "Pick",
  "Player",
  "Points",
  "Games",
  "Going rate",
  "Against it",
  "Best still on the board at his position",
];

/** The review of the picks made in a keeper league's 2026 draft, one of them traded for. */
export const draftReview: RosterReviewPage = {
  season: 2026,
  seasons: [2026],
  title: "Review of your teams' picks in the 2026 drafts",
  graded: "Graded on weeks 1 to 14.",
  teams: [
    {
      league: SYNTHETIC,
      skipped: null,
      summary: [],
      sections: [
        {
          heading: "A snake draft of 5 rounds and 2 teams.",
          lines: ["Your team made 2 picks."],
          tables: [
            {
              title: null,
              header: PICK_COLUMNS,
              rows: [
                ["1.01", "Wade Receiver (WR)", "245.00", "14", "249.67", "-4.67", "nobody scored more"],
                ["3.02*", "Wire Wonder (WR)", "266.00", "14", "189.00", "+77.00", "nobody scored more"],
              ],
              note: "* made with a pick your team traded for.",
            },
            {
              title: "Picks your team traded away, and what was taken with them",
              header: PICK_COLUMNS,
              rows: [["5.01", "Last Man (WR)", "28.00", "14", "249.67", "-221.67", "nobody scored more"]],
              note: null,
            },
          ],
          after: [],
        },
      ],
      closing: [
        "This is a keeper or dynasty league. A pick there can be worth more than this season, " +
          "which is all that is counted here.",
      ],
    },
  ],
  message: null,
  notes: ["Player statistics and schedules: nflverse (CC BY 4.0). Player ids: DynastyProcess."],
};
