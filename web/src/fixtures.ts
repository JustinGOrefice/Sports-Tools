// Made-up answers in the service's shapes, for the tests. Nothing here is a real league,
// team or player.

import type { LineupPage, Overview, Player, Settings, WaiversPage } from "./types";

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
  generated: "2026-12-17T12:00:00Z",
  teams: [
    {
      league,
      summary: "Projected points: 61.0 now, 66.6 with these changes (+5.6).",
      recommended_points: 66.6,
      changes: 1,
      coin_flips: 2,
    },
    { league: noTeam, summary: null, recommended_points: null, changes: 0, coin_flips: 0 },
  ],
};

const quarterback = player("Quinn Backer", { position: "QB", team: "KC", game: "DAL" });
const flex = player("Flex Option", { team: "GB", game: "@DET", injury_status: "Questionable" });
const tightEnd = player("Tad Ender", { position: "TE", team: "DET", game: "GB", points: 9.6 });

export const lineupPage: LineupPage = {
  league,
  season: 2026,
  week: 15,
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

export const settings: Settings = {
  version: "0.1.0",
  sleeper_username: "test_manager",
  odds_api_key_set: false,
  credits: ["Leagues, rosters and trending adds: Sleeper."],
};
