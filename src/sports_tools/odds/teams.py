"""The NFL's teams as the odds provider and the books name them, by the schedule's abbreviation.

The schedule and Sleeper write a team as "KC"; The Odds API and the bet log write it as
"Kansas City Chiefs". A bet is tied to a game by the team's nickname, "Chiefs", which no
two teams share and which a game typed in the owner's own words is likely to hold too.
"""

import re
from collections.abc import Mapping

# Each team's full name, by the abbreviation nflverse's schedule and Sleeper use.
NFL_TEAMS: Mapping[str, str] = {
    "ARI": "Arizona Cardinals",
    "ATL": "Atlanta Falcons",
    "BAL": "Baltimore Ravens",
    "BUF": "Buffalo Bills",
    "CAR": "Carolina Panthers",
    "CHI": "Chicago Bears",
    "CIN": "Cincinnati Bengals",
    "CLE": "Cleveland Browns",
    "DAL": "Dallas Cowboys",
    "DEN": "Denver Broncos",
    "DET": "Detroit Lions",
    "GB": "Green Bay Packers",
    "HOU": "Houston Texans",
    "IND": "Indianapolis Colts",
    "JAX": "Jacksonville Jaguars",
    "KC": "Kansas City Chiefs",
    "LAC": "Los Angeles Chargers",
    "LAR": "Los Angeles Rams",
    "LV": "Las Vegas Raiders",
    "MIA": "Miami Dolphins",
    "MIN": "Minnesota Vikings",
    "NE": "New England Patriots",
    "NO": "New Orleans Saints",
    "NYG": "New York Giants",
    "NYJ": "New York Jets",
    "PHI": "Philadelphia Eagles",
    "PIT": "Pittsburgh Steelers",
    "SEA": "Seattle Seahawks",
    "SF": "San Francisco 49ers",
    "TB": "Tampa Bay Buccaneers",
    "TEN": "Tennessee Titans",
    "WAS": "Washington Commanders",
}


def nickname(team: str) -> str | None:
    """The team's nickname, the last word of its name: "Chiefs" for KC. None when unknown."""
    name = NFL_TEAMS.get(team)
    return name.rsplit(" ", 1)[-1] if name else None


def named_in(text: str, team: str) -> bool:
    """Whether `text` names the team by its nickname, as a whole word in any case."""
    name = nickname(team)
    if name is None:
        return False
    return re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE) is not None
