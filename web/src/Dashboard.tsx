import { paths } from "./api";
import { Loaded, Prose, ReloadButton, Tag, WeekPicker } from "./components";
import { plural } from "./format";
import { links } from "./router";
import type { Overview, TeamSummary } from "./types";
import { useReport } from "./useReport";

function TeamCard({ team, week }: { team: TeamSummary; week: number | undefined }) {
  const { league } = team;
  return (
    <li className="card">
      <a className="league" href={links.lineup(league.league_id, week)}>
        <span className="name">{league.name}</span>
        {league.team_name === null ? (
          <span className="soft">You have no team in this league.</span>
        ) : (
          <span className="soft">
            {league.team_name}
            {league.record && ` · ${league.record}`}
          </span>
        )}
        {league.team_name !== null && (
          <span>
            <Prose text={team.summary ?? "This team has no players."} />
          </span>
        )}
        {team.summary !== null && (
          <span className="tags">
            {team.alerts > 0 && (
              <Tag kind="alert">{plural(team.alerts, "alert", "alerts")}</Tag>
            )}
            {team.changes > 0 ? (
              <Tag kind="new">{plural(team.changes, "change to make", "changes to make")}</Tag>
            ) : (
              <Tag>Lineup set</Tag>
            )}
            {team.coin_flips > 0 && (
              <Tag kind="flip">{plural(team.coin_flips, "coin flip", "coin flips")}</Tag>
            )}
          </span>
        )}
      </a>
    </li>
  );
}

function Leagues({ overview, week }: { overview: Overview; week: number | undefined }) {
  return (
    <>
      <p className="soft">
        {overview.user} · week {overview.week} of {overview.season}
      </p>
      <WeekPicker
        weeks={overview.weeks}
        current={overview.current_week}
        week={overview.week}
        to={links.dashboard}
      />
      {overview.teams.length === 0 ? (
        <p>You have no NFL leagues on Sleeper this season.</p>
      ) : (
        <ul className="cards">
          {overview.teams.map((team) => (
            <TeamCard key={team.league.league_id} team={team} week={week} />
          ))}
        </ul>
      )}
    </>
  );
}

/** Every league, for this week or for the week the address asks for. */
export function Dashboard({ week }: { week?: number }) {
  const { report, reloading, reload } = useReport<Overview>(paths.overview, { week });
  return (
    <main>
      <div className="heading">
        <h1>Your leagues</h1>
        <ReloadButton reloading={reloading} reload={reload} />
      </div>
      <Loaded
        report={report}
        back={week === undefined ? undefined : { href: links.dashboard(), text: "Show this week" }}
      >
        {(overview) => <Leagues overview={overview} week={week} />}
      </Loaded>
    </main>
  );
}
