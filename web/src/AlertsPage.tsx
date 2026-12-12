import { paths } from "./api";
import { Card, Loaded, Notes, Prose, ReloadButton, WeekPicker } from "./components";
import { links } from "./router";
import type { AlertsPage as Alerts, TeamAlerts } from "./types";
import { useReport } from "./useReport";

/** One league's alerts, or why there are none, under a link to its lineup. */
function TeamSection({ team, week }: { team: TeamAlerts; week: number | undefined }) {
  const { league } = team;
  return (
    <section>
      <h2>
        <a href={links.lineup(league.league_id, week)}>{league.name}</a>
      </h2>
      {league.team_name !== null && <p className="soft">{league.team_name}</p>}
      {team.remark !== null && (
        <p>
          <Prose text={team.remark} />
        </p>
      )}
      {team.alerts.length > 0 && (
        <ul className="cards">
          {team.alerts.map((alert, index) => (
            // A league can have two slots of the same name, so the position tells them apart.
            <Card
              key={`${alert.slot}-${String(index)}`}
              label={alert.slot}
              tone={alert.certain ? "alert" : "warning"}
              reasons={[alert.remedy]}
            >
              <span className="message">
                <Prose text={alert.message} />
              </span>
            </Card>
          ))}
        </ul>
      )}
    </section>
  );
}

/**
 * What needs fixing in each league's lineup as it is set: an empty slot, a starter who will
 * not score, or one who may sit. The words are the service's, as `sports-tools alerts`
 * prints them; the page only lays them out.
 */
export function AlertsPage({ week }: { week?: number }) {
  const { report, reloading, reload } = useReport<Alerts>(paths.alerts, { week });
  return (
    <main>
      <div className="heading">
        <h1>Alerts</h1>
        <ReloadButton reloading={reloading} reload={reload} />
      </div>
      <Loaded
        report={report}
        back={week === undefined ? undefined : { href: links.alerts(), text: "Show this week" }}
      >
        {(page) => (
          <>
            <p className="soft">
              <Prose text={page.heading} />
            </p>
            <WeekPicker
              weeks={page.weeks}
              current={page.current_week}
              week={page.week}
              to={links.alerts}
            />
            {page.teams.map((team) => (
              <TeamSection key={team.league.league_id} team={team} week={week} />
            ))}
            <Notes notes={page.notes} />
          </>
        )}
      </Loaded>
    </main>
  );
}
