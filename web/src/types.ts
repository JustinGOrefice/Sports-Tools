// The shapes the service answers in. They mirror src/sports_tools/api/schemas.py.

export interface Player {
  player_id: string;
  name: string;
  position: string | null;
  team: string | null;
  injury_status: string | null;
  /** Expected fantasy points under the league's scoring, and one standard deviation. */
  points: number | null;
  spread: number | null;
  /** "@DAL" away, "DAL" at home, "bye" on a bye, "" when there is no game. */
  game: string;
  kickoff: string | null;
  bye: boolean;
}

export interface Call {
  slot: string;
  player: Player | null;
  was: Player | null;
  alternative: Player | null;
  confidence: number | null;
  confidence_text: string;
  coin_flip: boolean;
  changed: boolean;
  locked: boolean;
  reasons: string[];
}

export interface BenchCall {
  player: Player;
  instead_of: Player | null;
  chance: number | null;
  verdict: string;
  coin_flip: boolean;
  reasons: string[];
}

export interface Change {
  text: string;
  // Starters who change slot to make room for it. They start either way.
  room: string[];
}

export interface Lineup {
  current_points: number;
  recommended_points: number;
  gain: number;
  summary: string;
  changes: Change[];
  calls: Call[];
  bench: BenchCall[];
}

export interface League {
  league_id: string;
  name: string;
  season: string;
  team_name: string | null;
  record: string | null;
}

export interface TeamSummary {
  league: League;
  summary: string | null;
  recommended_points: number | null;
  changes: number;
  coin_flips: number;
}

export interface Overview {
  user: string;
  season: number;
  week: number;
  generated: string;
  teams: TeamSummary[];
}

export interface LineupPage {
  league: League;
  season: number;
  week: number;
  generated: string;
  lineup: Lineup | null;
  notes: string[];
}

export interface Target {
  player: Player;
  drop: Player | null;
  gain: number;
  chance: number;
  chance_text: string;
  trending: boolean;
  reasons: string[];
}

export interface Watched {
  player: Player;
  note: string;
}

export interface Waivers {
  heading: string;
  targets: Target[];
  no_move: string | null;
  keeper_note: string | null;
  watched: Watched[];
}

export interface WaiversPage {
  league: League;
  season: number;
  week: number;
  waivers: Waivers | null;
  notes: string[];
}

export interface Settings {
  version: string;
  sleeper_username: string | null;
  odds_api_key_set: boolean;
  credits: string[];
}
