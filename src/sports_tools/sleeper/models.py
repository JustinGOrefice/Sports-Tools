"""Typed models for the responses of Sleeper's documented API.

Every model ignores fields it does not name, so a field Sleeper adds does not break
parsing. Fields Sleeper sends as null, or leaves out, have defaults.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

# Sleeper marks an empty starting slot with this player id.
EMPTY_SLOT = "0"

BENCH_SLOT = "BN"

# The value of a league's waiver_type when claims are paid for from a budget.
BUDGET_WAIVER_TYPE = 2

# The value of a league's type when its rosters carry over from one season to the next.
DYNASTY_LEAGUE_TYPE = 2

# The values of a league's playoff_round_type when the final lasts two weeks, and when
# every round does. Otherwise each round lasts one week.
TWO_WEEK_FINAL = 1
TWO_WEEK_ROUNDS = 2

# The value of a league's playoff_seed_type when it re-seeds its bracket after each round.
# Sleeper does not document it; the owner's league that sends it re-seeds. 0 keeps the
# bracket as it was drawn.
RESEEDED = 1

# The status of a draft in which every pick has been made, and the type of a draft in
# which players are bought and not picked in turn.
DRAFT_COMPLETE = "complete"
AUCTION_DRAFT = "auction"

# The type of a transaction in which teams swap players, picks or budget, and the status
# of one that went through.
TRADE = "trade"
WAIVER = "waiver"
FREE_AGENT = "free_agent"
TRANSACTION_COMPLETE = "complete"

# The positions each starting slot accepts. A slot that is not listed accepts only the
# position of the same name.
SLOT_ELIGIBILITY: Mapping[str, frozenset[str]] = {
    "FLEX": frozenset({"RB", "WR", "TE"}),
    "SUPER_FLEX": frozenset({"QB", "RB", "WR", "TE"}),
    "WRRB_FLEX": frozenset({"RB", "WR"}),
    "REC_FLEX": frozenset({"WR", "TE"}),
    "IDP_FLEX": frozenset({"DL", "LB", "DB"}),
}


def _none_to_empty_list(value: object) -> object:
    return [] if value is None else value


def _none_to_empty_dict(value: object) -> object:
    return {} if value is None else value


# Sleeper sends null where a list or an object would be empty.
StrList = Annotated[list[str], BeforeValidator(_none_to_empty_list)]
FloatList = Annotated[list[float], BeforeValidator(_none_to_empty_list)]
FloatMap = Annotated[dict[str, float], BeforeValidator(_none_to_empty_dict)]


class SleeperModel(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True, coerce_numbers_to_str=True)


class User(SleeperModel):
    user_id: str
    username: str | None = None
    display_name: str | None = None
    avatar: str | None = None

    @property
    def name(self) -> str:
        return self.display_name or self.username or self.user_id


class LeagueUser(SleeperModel):
    """A member of a league."""

    user_id: str
    display_name: str | None = None
    is_owner: bool | None = None
    metadata: Annotated[dict[str, object], BeforeValidator(_none_to_empty_dict)] = Field(
        default_factory=dict
    )

    @property
    def team_name(self) -> str | None:
        name = self.metadata.get("team_name")
        return name if isinstance(name, str) and name else None


@dataclass(frozen=True)
class ScoringSettings:
    """A league's points for each unit of each statistic, keyed by Sleeper's stat names."""

    weights: Mapping[str, float]

    def points(self, stats: Mapping[str, float]) -> float:
        """Fantasy points for a stat line. A statistic the league does not score counts 0."""
        return sum(amount * self.weights.get(stat, 0.0) for stat, amount in stats.items())

    @property
    def points_per_reception(self) -> float:
        return self.weights.get("rec", 0.0)


@dataclass(frozen=True)
class RosterSlots:
    """A league's lineup shape: the starting slots, in Sleeper's order, and the bench size."""

    starting: tuple[str, ...]
    bench: int

    @classmethod
    def from_positions(cls, positions: list[str]) -> RosterSlots:
        starting = tuple(slot for slot in positions if slot != BENCH_SLOT)
        return cls(starting=starting, bench=len(positions) - len(starting))

    @staticmethod
    def eligible_positions(slot: str) -> frozenset[str]:
        return SLOT_ELIGIBILITY.get(slot, frozenset({slot}))


class LeagueSettings(SleeperModel):
    """The league settings later phases read. Sleeper sends many more."""

    type: int | None = None
    best_ball: int | None = None
    # 1 when each team also plays the league's median score each week.
    league_average_match: int | None = None
    playoff_week_start: int | None = None
    # How many weeks a playoff round lasts: see TWO_WEEK_FINAL and TWO_WEEK_ROUNDS.
    playoff_round_type: int | None = None
    # Whether the bracket is re-seeded after each round: see RESEEDED.
    playoff_seed_type: int | None = None
    # How many teams make the playoffs.
    playoff_teams: int | None = None
    # How many divisions the league has. None or 0 without any.
    divisions: int | None = None
    # The first week of the regular season.
    start_week: int | None = None
    reserve_slots: int | None = None
    taxi_slots: int | None = None
    waiver_type: int | None = None
    waiver_budget: int | None = None

    @property
    def uses_waiver_budget(self) -> bool:
        return self.waiver_type == BUDGET_WAIVER_TYPE


class League(SleeperModel):
    league_id: str
    name: str
    season: str
    sport: str = "nfl"
    status: str | None = None
    season_type: str | None = None
    total_rosters: int | None = None
    draft_id: str | None = None
    previous_league_id: str | None = None
    settings: LeagueSettings = Field(default_factory=LeagueSettings)
    scoring_settings: FloatMap = Field(default_factory=dict)
    roster_positions: StrList = Field(default_factory=list)

    @property
    def scoring(self) -> ScoringSettings:
        return ScoringSettings(self.scoring_settings)

    @property
    def roster_slots(self) -> RosterSlots:
        return RosterSlots.from_positions(self.roster_positions)


class RosterSettings(SleeperModel):
    wins: int = 0
    losses: int = 0
    ties: int = 0
    fpts: int = 0
    fpts_decimal: int = 0
    fpts_against: int = 0
    fpts_against_decimal: int = 0
    waiver_position: int | None = None
    waiver_budget_used: int = 0
    total_moves: int = 0

    @property
    def points_for(self) -> float:
        return self.fpts + self.fpts_decimal / 100

    @property
    def points_against(self) -> float:
        return self.fpts_against + self.fpts_against_decimal / 100


class Roster(SleeperModel):
    roster_id: int
    league_id: str | None = None
    owner_id: str | None = None
    co_owners: StrList = Field(default_factory=list)
    starters: StrList = Field(default_factory=list)
    players: StrList = Field(default_factory=list)
    reserve: StrList = Field(default_factory=list)
    taxi: StrList = Field(default_factory=list)
    settings: RosterSettings = Field(default_factory=RosterSettings)

    def is_managed_by(self, user_id: str) -> bool:
        return user_id == self.owner_id or user_id in self.co_owners

    @property
    def bench(self) -> list[str]:
        """Players who are not starting and are not on the reserve or taxi lists."""
        elsewhere = {*self.starters, *self.reserve, *self.taxi}
        return [player for player in self.players if player not in elsewhere]


class Matchup(SleeperModel):
    """One roster's side of a week. Two rosters with the same matchup_id play each other."""

    roster_id: int
    matchup_id: int | None = None
    points: float | None = None
    custom_points: float | None = None
    starters: StrList = Field(default_factory=list)
    players: StrList = Field(default_factory=list)
    starters_points: FloatList = Field(default_factory=list)
    players_points: FloatMap = Field(default_factory=dict)


class BracketSource(SleeperModel):
    """Where a side of a bracket match comes from: the winner or the loser of a match."""

    winner: int | None = Field(default=None, alias="w")
    loser: int | None = Field(default=None, alias="l")


class BracketMatch(SleeperModel):
    """One match of a playoff bracket, as Sleeper documents it.

    Each side holds a roster id once its team is known, and its source names the match
    whose winner or loser fills it. The winner and loser are set once the match is decided.
    """

    round_number: int = Field(alias="r")
    number: int = Field(alias="m")
    team1: int | None = Field(default=None, alias="t1")
    team2: int | None = Field(default=None, alias="t2")
    winner: int | None = Field(default=None, alias="w")
    loser: int | None = Field(default=None, alias="l")
    team1_from: BracketSource | None = Field(default=None, alias="t1_from")
    team2_from: BracketSource | None = Field(default=None, alias="t2_from")

    @model_validator(mode="before")
    @classmethod
    def _source_in_place_of_team(cls, data: object) -> object:
        """Sleeper's documentation also shows a side's source where its team would be."""
        if not isinstance(data, dict):
            return data
        found = dict(data)
        for side in ("t1", "t2"):
            value = found.get(side)
            if isinstance(value, dict):
                found[side] = None
                if found.get(f"{side}_from") is None:
                    found[f"{side}_from"] = value
        return found

    @property
    def teams(self) -> tuple[int, ...]:
        """The teams known to play in it."""
        return tuple(team for team in (self.team1, self.team2) if team is not None)


class DraftSettings(SleeperModel):
    """The draft settings the review reads. Sleeper sends many more."""

    rounds: int | None = None
    teams: int | None = None


class Draft(SleeperModel):
    """One of a league's drafts. Most leagues have one, and a dynasty league can have several."""

    draft_id: str
    league_id: str | None = None
    season: str | None = None
    # How the picks were made: "snake", "linear" or "auction".
    type: str | None = None
    # "complete" once every pick has been made.
    status: str | None = None
    settings: Annotated[DraftSettings, BeforeValidator(_none_to_empty_dict)] = Field(
        default_factory=DraftSettings
    )
    # When the draft began and when its last pick was made, in milliseconds since 1970.
    start_time: int | None = None
    last_picked: int | None = None
    # The roster each column of the draft board began with, by the column's number. Only
    # the call for one draft gives it. A pick made from a column by another roster was
    # traded.
    slot_to_roster_id: Annotated[dict[str, int | None], BeforeValidator(_none_to_empty_dict)] = (
        Field(default_factory=dict)
    )

    def first_owner(self, slot: int | None) -> int | None:
        """The roster a column of the board began with. None when Sleeper does not say."""
        return None if slot is None else self.slot_to_roster_id.get(str(slot))

    @property
    def is_complete(self) -> bool:
        return self.status == DRAFT_COMPLETE

    @property
    def ended(self) -> datetime | None:
        """When the last pick was made, or else when the draft began. None without either."""
        moment = self.last_picked or self.start_time
        return datetime.fromtimestamp(moment / 1000, UTC) if moment else None

    @property
    def is_auction(self) -> bool:
        return self.type == AUCTION_DRAFT


class PickMetadata(SleeperModel):
    """What Sleeper recorded about the player when he was picked."""

    first_name: str | None = None
    last_name: str | None = None
    position: str | None = None
    team: str | None = None

    @property
    def name(self) -> str | None:
        parts = [part for part in (self.first_name, self.last_name) if part]
        return " ".join(parts) or None


class DraftPick(SleeperModel):
    """One pick of a draft."""

    player_id: str
    # The pick's number in the whole draft, from 1.
    pick_no: int
    round: int
    # The column of the draft board the pick was made from.
    draft_slot: int | None = None
    roster_id: int | None = None
    # The user who made the pick. Sleeper leaves it empty for a team without a user.
    picked_by: str | None = None
    is_keeper: bool | None = None
    metadata: Annotated[PickMetadata, BeforeValidator(_none_to_empty_dict)] = Field(
        default_factory=PickMetadata
    )


class TradedPick(SleeperModel):
    """A future draft pick that changed hands."""

    # The season of the draft the pick belongs to, and its round.
    season: str
    round: int
    # The roster the pick began with: it is that team's place in each round.
    roster_id: int
    # The roster that gave it up in this trade, and the one that got it.
    previous_owner_id: int | None = None
    owner_id: int | None = None


class BudgetMove(SleeperModel):
    """Waiver budget sent from one roster to another in a trade."""

    sender: int
    receiver: int
    amount: int


class Transaction(SleeperModel):
    """A trade, a waiver claim or a free-agent move."""

    transaction_id: str
    # "trade", "waiver" or "free_agent".
    type: str
    # "complete" once it went through, and "failed" for a waiver claim that did not.
    status: str | None = None
    # The week it was made in.
    leg: int | None = None
    # A waiver claim's bid, as {"waiver_bid": 44}, in a league with a waiver budget.
    settings: Annotated[dict[str, object], BeforeValidator(_none_to_empty_dict)] = Field(
        default_factory=dict
    )
    # Sleeper's notes, such as why a claim did not go through.
    metadata: Annotated[dict[str, object], BeforeValidator(_none_to_empty_dict)] = Field(
        default_factory=dict
    )
    # The rosters involved.
    roster_ids: Annotated[list[int], BeforeValidator(_none_to_empty_list)] = Field(
        default_factory=list
    )
    # The players added and dropped, each with the roster he went to or left.
    adds: Annotated[dict[str, int], BeforeValidator(_none_to_empty_dict)] = Field(
        default_factory=dict
    )
    drops: Annotated[dict[str, int], BeforeValidator(_none_to_empty_dict)] = Field(
        default_factory=dict
    )
    draft_picks: Annotated[list[TradedPick], BeforeValidator(_none_to_empty_list)] = Field(
        default_factory=list
    )
    waiver_budget: Annotated[list[BudgetMove], BeforeValidator(_none_to_empty_list)] = Field(
        default_factory=list
    )
    # When it was proposed and when its status last changed, in milliseconds since 1970.
    created: int | None = None
    status_updated: int | None = None

    @property
    def is_complete(self) -> bool:
        return self.status == TRANSACTION_COMPLETE

    @property
    def is_completed_trade(self) -> bool:
        return self.type == TRADE and self.is_complete

    @property
    def is_completed_move(self) -> bool:
        """A waiver claim or free-agent move that went through."""
        return self.type in (WAIVER, FREE_AGENT) and self.is_complete

    @property
    def is_failed_claim(self) -> bool:
        return self.type == WAIVER and not self.is_complete

    @property
    def bid(self) -> int | None:
        """A waiver claim's bid, when the league has a waiver budget."""
        bid = self.settings.get("waiver_bid")
        return bid if isinstance(bid, int) and not isinstance(bid, bool) else None

    @property
    def notes(self) -> str | None:
        notes = self.metadata.get("notes")
        return notes if isinstance(notes, str) and notes else None

    @property
    def made(self) -> datetime | None:
        """When it went through, or else when it was proposed. None without either."""
        moment = self.status_updated or self.created
        return datetime.fromtimestamp(moment / 1000, UTC) if moment else None


class NflState(SleeperModel):
    """Where the NFL calendar stands."""

    season: str
    season_type: str
    week: int
    leg: int | None = None
    display_week: int | None = None
    league_season: str | None = None
    league_create_season: str | None = None
    previous_season: str | None = None
    season_start_date: str | None = None

    @property
    def current_league_season(self) -> str:
        """The season whose leagues are active, which runs ahead of `season` in the offseason."""
        return self.league_season or self.season


class Player(SleeperModel):
    player_id: str
    first_name: str | None = None
    last_name: str | None = None
    full_name: str | None = None
    position: str | None = None
    fantasy_positions: StrList = Field(default_factory=list)
    team: str | None = None
    status: str | None = None
    active: bool | None = None
    injury_status: str | None = None
    age: int | None = None
    years_exp: int | None = None
    depth_chart_position: str | None = None
    depth_chart_order: int | None = None
    search_rank: int | None = None

    @property
    def name(self) -> str:
        if self.full_name:
            return self.full_name
        parts = [part for part in (self.first_name, self.last_name) if part]
        return " ".join(parts) or self.player_id


class TrendingPlayer(SleeperModel):
    """How many times a player was added or dropped across Sleeper in the lookback window."""

    player_id: str
    count: int
