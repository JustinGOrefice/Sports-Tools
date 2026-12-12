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
  /** How many alerts its lineup has as it is set. 0 when it was not checked. */
  alerts: number;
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

/** One starting slot in a matchup, and the points it counts for. */
export interface Starter {
  slot: string;
  /** Null when the slot is empty. */
  player: Player | null;
  /**
   * The points the slot counts for, and one standard deviation around them. The spread is
   * null when nothing about them is left to chance: a game over, or a starter who will not
   * score.
   */
  points: number;
  spread: number | null;
  /** Such as "scored", "bye" or "4.2 so far, game on". Empty when the points are the projection. */
  label: string;
}

export interface Side {
  team_name: string;
  /** The title the command line gives this team's starters. */
  title: string;
  points: number;
  spread: number;
  starters: Starter[];
}

export interface Matchup {
  opponent: string;
  /**
   * The chance to win and the projected scores, as set and with the changes, in words. In a
   * playoff round over two weeks the chance is for the round, with the other week's score.
   */
  headline: string[];
  /** For the round, in a playoff round over two weeks, as is the recommended lineup's. */
  chance: number;
  chance_text: string;
  /** Null, and empty, when the start/sit engine would start the same players. */
  recommended_chance: number | null;
  recommended_chance_text: string;
  changes: Change[];
  /** Whether a riskier or a steadier bench player raises the chance to win, in words. */
  risk: string[];
  mine: Side;
  theirs: Side;
  /** What the figures leave out or rest on, for this matchup. */
  cautions: string[];
}

export interface MatchupPage {
  league: League;
  season: number;
  week: number;
  weeks: number[];
  current_week: number;
  generated: string;
  /** Null when there is no chance to win to give, and `skipped` says why. */
  matchup: Matchup | null;
  skipped: string | null;
  notes: string[];
}

export interface Playoffs {
  /** The chance to win the title and the next match on the way, or who won it, in words. */
  headline: string[];
  /** The line that leads into the table of teams that can still win the title. */
  table_lead: string;
  /**
   * Each of those teams, with its chance to reach the final and to win it. No rows once the
   * title is decided.
   */
  table: Table;
  /** What the figures rest on, for this league. */
  cautions: string[];
}

export interface Race {
  /**
   * The chance to make the playoffs, and of a bye while one is in reach, and how many teams
   * make it.
   */
  headline: string[];
  /** The line that leads into the table of every team. */
  table_lead: string;
  /** Every team, with its record and points and its chances. */
  table: Table;
}

export interface PlayoffsPage {
  league: League;
  season: number;
  /** The week the figures are from: always the week it is now. */
  week: number;
  generated: string;
  /**
   * The chance to make the playoffs, while the regular season has games left. Null, with
   * `race_skipped` null too, once it has none.
   */
  race: Race | null;
  /** Why there is no chance to make the playoffs, when the regular season has games left. */
  race_skipped: string | null;
  /** Null when there is no chance at the title to give, and `skipped` says why. */
  playoffs: Playoffs | null;
  skipped: string | null;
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

/** A part of a report under its own title, as the command line prints it. */
export interface Section {
  title: string;
  items: Item[];
}

/** What rides on each NFL game in a week, across every league and every open bet. */
export interface ExposurePage {
  season: number;
  week: number;
  weeks: number[];
  current_week: number;
  generated: string;
  heading: string;
  remarks: string[];
  sections: Section[];
  notes: string[];
}

/** A slot in a lineup as it is set that will not score, or may not. */
export interface Alert {
  slot: string;
  /** Whether the slot will score nothing as it stands, rather than only perhaps. */
  certain: boolean;
  message: string;
  /** Who on the bench could take the slot, or why nobody there can. */
  remedy: string;
}

export interface TeamAlerts {
  league: League;
  alerts: Alert[];
  /** Why the lineup was not checked, or that nothing in it needs fixing. Null with alerts. */
  remark: string | null;
}

/** What needs fixing in each league's lineup as it is set, as `sports-tools alerts` says. */
export interface AlertsPage {
  season: number;
  week: number;
  weeks: number[];
  current_week: number;
  generated: string;
  heading: string;
  teams: TeamAlerts[];
  notes: string[];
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

/** A link to the review of a week that is over, or of a whole season, in the service's words. */
export interface ReviewLink {
  season: number;
  /** Null for the whole of a season that is over. */
  week: number | null;
  text: string;
}

/** The review of one league's lineups, as `sports-tools review` prints it. */
export interface TeamReview {
  league: League;
  /** Why there is nothing to review in this league. Null when there is a review. */
  skipped: string | null;
  /** The season in a few sentences, with where the tool's difference comes from under its line. */
  summary: Item[];
  /** Each week's figures, then what the tool and the best lineup would have changed. */
  table: Table;
  weeks: Item[];
}

/** The review of the lineups set in a season, with the seasons and the weeks to choose from. */
export interface ReviewPage {
  season: number;
  /** Every season with leagues of the user's, the latest first. */
  seasons: number[];
  /** The season's finished weeks, any of which can be reviewed alone. */
  finished: number[];
  /** The week reviewed alone, or null for every finished week. */
  week: number | null;
  /** Which weeks are reviewed, empty when none is, and the projections behind the tool. */
  title: string;
  source: string;
  teams: TeamReview[];
  /** Why nothing is reviewed, when no week is finished or the week asked for is not. */
  message: string | null;
  notes: string[];
}

/** A table of a draft, a trade or a waiver move, as `sports-tools review` prints it. */
export interface RosterTable {
  /** What the table holds, when a section has more than one: "You got", "You gave up". */
  title: string | null;
  header: string[];
  rows: string[][];
  /** What a mark in the table means, when a row has one. */
  note: string | null;
}

/** One draft, trade or waiver move. */
export interface RosterSection {
  heading: string;
  /** What it came to, before its tables. */
  lines: string[];
  tables: RosterTable[];
  /** What else it brought, after its tables. */
  after: string[];
}

/** One league's draft, trades or waiver moves. */
export interface RosterTeam {
  league: League;
  /** Why there is nothing to review in this league. Null when there is a review. */
  skipped: string | null;
  /** The league's trades or moves in a few sentences. Each draft has its own. */
  summary: string[];
  sections: RosterSection[];
  /** That a keeper or dynasty league's players can be worth more than this season. */
  closing: string[];
}

/** The review of a season's draft, trades or waiver moves. */
export interface RosterReviewPage {
  season: number;
  /** Every season with leagues of the user's, the latest first. */
  seasons: number[];
  /** The review's title and the weeks it grades on, empty when no week is finished. */
  title: string;
  graded: string;
  teams: RosterTeam[];
  /** Why nothing is reviewed, when no week of the season is finished. */
  message: string | null;
  notes: string[];
}
