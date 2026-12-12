import { paths } from "./api";
import { DataTable, Lines, Loaded, Notes, Outline, Prose, ReloadButton } from "./components";
import { go, links } from "./router";
import type { Item, ReviewPage as Review, TeamReview } from "./types";
import { useReport } from "./useReport";

/** The seasons with leagues of the user's. The latest is what the page shows by default. */
function SeasonPicker({ page }: { page: Review }) {
  const [latest] = page.seasons;
  return (
    <label className="week">
      Season{" "}
      <select
        value={page.season}
        onChange={(event) => {
          const chosen = Number(event.target.value);
          // Another season has weeks of its own, so the week chosen is left behind.
          go(links.review(chosen === latest ? undefined : chosen));
        }}
      >
        {page.seasons.map((season) => (
          <option key={season} value={season}>
            {season}
          </option>
        ))}
      </select>
    </label>
  );
}

/** Every finished week of the season together, or one of them alone. */
function WeekChoice({ page, season }: { page: Review; season: number | undefined }) {
  return (
    <label className="week">
      Week{" "}
      <select
        value={page.week ?? ""}
        onChange={(event) => {
          const chosen = event.target.value;
          go(links.review(season, chosen === "" ? undefined : Number(chosen)));
        }}
      >
        <option value="">Every finished week</option>
        {page.finished.map((week) => (
          <option key={week} value={week}>
            {week}
          </option>
        ))}
      </select>
    </label>
  );
}

/** The season in a few sentences. Where the tool's difference comes from is listed under its line. */
function Summary({ items }: { items: Item[] }) {
  return (
    <>
      {items.map((item, index) => (
        <div key={index}>
          <p>
            <Prose text={item.text} />
          </p>
          {item.items.length > 0 && (
            <ul>
              {item.items.map((under, place) => (
                <li key={place}>
                  <Prose text={under.text} />
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}
    </>
  );
}

function TeamSection({ team }: { team: TeamReview }) {
  const { league } = team;
  return (
    <section>
      <h2>{league.name}</h2>
      {league.team_name !== null && (
        <p className="soft">
          {league.team_name}
          {league.record && ` · ${league.record}`} · {league.season}
        </p>
      )}
      {team.skipped !== null ? (
        <p>
          <Prose text={team.skipped} />
        </p>
      ) : (
        <>
          <Summary items={team.summary} />
          <DataTable
            table={team.table}
            label={`Week by week in ${league.name}`}
            className="weeks"
          />
          <Outline items={team.weeks} />
        </>
      )}
    </section>
  );
}

/**
 * Looks back at the lineups set in a season, as `sports-tools review` does: against the
 * best there was each week and the tool's own. `season` and `week` are what the address
 * asks for, and left out for the latest season and every finished week of it.
 */
export function ReviewPage({ season, week }: { season?: number; week?: number }) {
  const { report, reloading, reload } = useReport<Review>(paths.review, { season, week });
  const chosen = season !== undefined || week !== undefined;
  return (
    <main>
      <Loaded
        report={report}
        back={chosen ? { href: links.review(), text: "Show the latest season" } : undefined}
      >
        {(page) => (
          <>
            <div className="heading">
              <h1>Review</h1>
              <ReloadButton reloading={reloading} reload={reload} />
            </div>
            <SeasonPicker page={page} />
            {page.finished.length > 0 && <WeekChoice page={page} season={season} />}
            {page.message !== null && (
              <p>
                <Prose text={page.message} />
              </p>
            )}
            {page.title !== "" && (
              <>
                <p>
                  <strong>{page.title}</strong>
                </p>
                <Lines lines={[page.source]} soft />
              </>
            )}
            {page.teams.map((team) => (
              <TeamSection key={team.league.league_id} team={team} />
            ))}
            <Notes notes={page.notes} />
          </>
        )}
      </Loaded>
    </main>
  );
}
