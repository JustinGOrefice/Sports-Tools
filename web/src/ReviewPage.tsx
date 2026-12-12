import { paths } from "./api";
import { DataTable, Lines, Loaded, Notes, Outline, Prose, ReloadButton } from "./components";
import { go, links } from "./router";
import type { ReviewTab, RosterTab } from "./router";
import type {
  Item,
  League,
  ReviewPage as Review,
  RosterReviewPage,
  RosterSection,
  RosterTeam,
  TeamReview,
} from "./types";
import { useReport } from "./useReport";

/** Where each tab is, in a season or, left out, in the latest one. */
const TABS: [ReviewTab, string, (season?: number) => string][] = [
  ["lineups", "Lineups", (season) => links.review(season)],
  ["draft", "Draft", links.reviewDraft],
  ["trades", "Trades", links.reviewTrades],
  ["waivers", "Waivers", links.reviewWaivers],
];

const ROSTER_PATHS: Record<RosterTab, string> = {
  draft: paths.reviewDraft,
  trades: paths.reviewTrades,
  waivers: paths.reviewWaivers,
};

const ROSTER_LINKS: Record<RosterTab, (season?: number) => string> = {
  draft: links.reviewDraft,
  trades: links.reviewTrades,
  waivers: links.reviewWaivers,
};

// How each review's tables are laid out: a draft's player is in its second column, and a
// draft's and a waiver move's last column is a sentence.
const TABLE_CLASSES: Record<RosterTab, string> = {
  draft: "picks",
  trades: "players",
  waivers: "pickups",
};

/**
 * The seasons with leagues of the user's. The latest is what a tab shows by default, so
 * choosing it leaves the season out of the address.
 */
function SeasonPicker({
  seasons,
  season,
  link,
}: {
  seasons: number[];
  season: number;
  link: (season?: number) => string;
}) {
  const [latest] = seasons;
  return (
    <label className="week">
      Season{" "}
      <select
        value={season}
        onChange={(event) => {
          const chosen = Number(event.target.value);
          // Another season has weeks of its own, so a week chosen is left behind.
          go(link(chosen === latest ? undefined : chosen));
        }}
      >
        {seasons.map((year) => (
          <option key={year} value={year}>
            {year}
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

/** A league's name, with the user's team, its record and the season under it. */
function LeagueHeading({ league }: { league: League }) {
  return (
    <>
      <h2>{league.name}</h2>
      {league.team_name !== null && (
        <p className="soft">
          {league.team_name}
          {league.record && ` · ${league.record}`} · {league.season}
        </p>
      )}
    </>
  );
}

/** Why there is nothing to review in a league. */
function Skipped({ text }: { text: string }) {
  return (
    <p>
      <Prose text={text} />
    </p>
  );
}

function TeamSection({ team }: { team: TeamReview }) {
  const { league } = team;
  return (
    <section>
      <LeagueHeading league={league} />
      {team.skipped !== null ? (
        <Skipped text={team.skipped} />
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

/** The heading every tab shares, with the button that reads Sleeper again. */
function Heading({ reloading, reload }: { reloading: boolean; reload: () => void }) {
  return (
    <div className="heading">
      <h1>Review</h1>
      <ReloadButton reloading={reloading} reload={reload} />
    </div>
  );
}

/** Why nothing is reviewed, or the review's title and the line under it. */
function Lead({ message, title, under }: { message: string | null; title: string; under: string }) {
  return (
    <>
      {message !== null && (
        <p>
          <Prose text={message} />
        </p>
      )}
      {title !== "" && (
        <>
          <p>
            <strong>{title}</strong>
          </p>
          <Lines lines={[under]} soft />
        </>
      )}
    </>
  );
}

/**
 * Looks back at the lineups set in a season, as `sports-tools review` does: against the
 * best there was each week and the tool's own. `season` and `week` are what the address
 * asks for, and left out for the latest season and every finished week of it.
 */
function LineupsReview({ season, week }: { season?: number; week?: number }) {
  const { report, reloading, reload } = useReport<Review>(paths.review, { season, week });
  const chosen = season !== undefined || week !== undefined;
  return (
    <Loaded
      report={report}
      back={chosen ? { href: links.review(), text: "Show the latest season" } : undefined}
    >
      {(page) => (
        <>
          <Heading reloading={reloading} reload={reload} />
          <SeasonPicker
            seasons={page.seasons}
            season={page.season}
            link={(year) => links.review(year)}
          />
          {page.finished.length > 0 && <WeekChoice page={page} season={season} />}
          <Lead message={page.message} title={page.title} under={page.source} />
          {page.teams.map((team) => (
            <TeamSection key={team.league.league_id} team={team} />
          ))}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

/** A draft, a trade or a waiver move: what it came to, its tables, and what else it brought. */
function RosterSectionCard({ section, tab }: { section: RosterSection; tab: RosterTab }) {
  return (
    <section className="card">
      <h3>
        <Prose text={section.heading} />
      </h3>
      <Lines lines={section.lines} />
      {section.tables.map((table, index) => (
        <div key={index}>
          {table.title !== null && <h4>{table.title}</h4>}
          <DataTable
            table={table}
            label={table.title ?? section.heading}
            className={`moves ${TABLE_CLASSES[tab]}`}
          />
          {table.note !== null && <Lines lines={[table.note]} soft />}
        </div>
      ))}
      <Lines lines={section.after} />
    </section>
  );
}

function RosterTeamSection({ team, tab }: { team: RosterTeam; tab: RosterTab }) {
  return (
    <section>
      <LeagueHeading league={team.league} />
      {team.skipped !== null ? (
        <Skipped text={team.skipped} />
      ) : (
        <>
          <Lines lines={team.summary} />
          {team.sections.map((section, index) => (
            <RosterSectionCard key={index} section={section} tab={tab} />
          ))}
          <Lines lines={team.closing} soft />
        </>
      )}
    </section>
  );
}

/**
 * Looks back at a season's draft, trades or waiver moves, as `sports-tools review draft`,
 * `review trades` and `review waivers` do. Each is graded on every finished week.
 */
function RosterReview({ tab, season }: { tab: RosterTab; season?: number }) {
  const { report, reloading, reload } = useReport<RosterReviewPage>(ROSTER_PATHS[tab], { season });
  const link = ROSTER_LINKS[tab];
  return (
    <Loaded
      report={report}
      back={season !== undefined ? { href: link(), text: "Show the latest season" } : undefined}
    >
      {(page) => (
        <>
          <Heading reloading={reloading} reload={reload} />
          <SeasonPicker seasons={page.seasons} season={page.season} link={link} />
          <Lead message={page.message} title={page.title} under={page.graded} />
          {page.teams.map((team) => (
            <RosterTeamSection key={team.league.league_id} team={team} tab={tab} />
          ))}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

/**
 * The review of a season: the lineups, a week at a time or all together, and the draft,
 * the trades and the waiver moves. A season chosen stays as the tabs change.
 */
export function ReviewPage({
  tab,
  season,
  week,
}: {
  tab: ReviewTab;
  season?: number;
  week?: number;
}) {
  return (
    <main>
      <nav className="tabs" aria-label="Review">
        {TABS.map(([name, label, link]) => (
          <a key={name} href={link(season)} aria-current={tab === name ? "page" : undefined}>
            {label}
          </a>
        ))}
      </nav>
      {tab === "lineups" ? (
        <LineupsReview season={season} week={week} />
      ) : (
        <RosterReview key={tab} tab={tab} season={season} />
      )}
    </main>
  );
}
