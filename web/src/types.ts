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
  /** The week shown, the season's weeks that have games, and the week it is now. */
  week: number;
  weeks: number[];
  current_week: number;
  generated: string;
  teams: TeamSummary[];
}

export interface LineupPage {
  league: League;
  season: number;
  week: number;
  weeks: number[];
  current_week: number;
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
  weeks: number[];
  current_week: number;
  waivers: Waivers | null;
  notes: string[];
}

export interface Settings {
  version: string;
  sleeper_username: string | null;
  odds_api_key_set: boolean;
  credits: string[];
}

/** What the app says under every page: whose project it is and where to get help. */
export interface Notice {
  lines: string[];
}

/** A line of a report, with the lines the command line indents under it. */
export interface Item {
  text: string;
  items: Item[];
}

/** Where the page's prices stand. Opening a page never reads prices; only the button does. */
export interface Prices {
  /** Whether the page holds prices. */
  read: boolean;
  /** What to say about them: their age, what a read costs, the credits left. */
  lines: string[];
  /** Whether the button can read prices now: there is a key and something to read. */
  can_read: boolean;
  /** What a read costs, in credits of The Odds API. 0 when recent prices are reused. */
  credits: number;
}

export interface PromosPage {
  heading: string;
  promotions: Item[];
  remarks: string[];
  notes: string[];
  prices: Prices;
}

export interface SmartBetsPage {
  heading: string;
  summary: string[];
  bets: Item[];
  notes: string[];
  prices: Prices;
}

export interface BetItem {
  id: number;
  /** Whether the bet is still to be settled. */
  open: boolean;
  item: Item;
}

export interface BetsPage {
  heading: string;
  /** What to say in place of the log, such as that there is none yet. */
  notice: string | null;
  sections: Item[];
  open: string | null;
  bets: BetItem[];
  notes: string[];
}

export interface BankrollPage {
  notice: string | null;
  sections: Item[];
  notes: string[];
}

export interface SummaryPage {
  year: number;
  /** The years the log holds bets for. */
  years: number[];
  title: string[];
  sections: Item[];
  remarks: string[];
  notes: string[];
}

/** A table as the engine words it: every cell is already text. */
export interface Table {
  header: string[];
  rows: string[][];
}

/** One band of calls on the calibration chart. The figures are probabilities, 0 to 1. */
export interface BandPoint {
  label: string;
  stated: number;
  right: number;
  margin: number | null;
}

export interface BacktestRun {
  generated: string;
  /** Where it was run from: "the app" or "the command line". */
  source: string;
  title: string;
  setup: string[];
  calls_title: string;
  bands: Table | null;
  chart: BandPoint[];
  chart_note: string;
  scores: string[];
  accuracy_title: string | null;
  accuracy: Table | null;
  accuracy_note: string;
  notes: string[];
}

export interface BacktestPage {
  /** The last run kept, if there is one. */
  run: BacktestRun | null;
  /** Whether the service is running one now. */
  running: boolean;
  how: string[];
}
