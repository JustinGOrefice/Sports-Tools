import { paths } from "./api";
import { Lines, Loaded, Notes, Outline, Prose, ReloadButton, WeekPicker } from "./components";
import { links } from "./router";
import type { ExposurePage as Exposure } from "./types";
import { useReport } from "./useReport";

/**
 * What rides on each NFL game in a week: the starters for you and against you in every
 * league, and your open bets. The words are the service's, as `sports-tools exposure`
 * prints them; the page only lays them out.
 */
export function ExposurePage({ week }: { week?: number }) {
  const { report, reloading, reload } = useReport<Exposure>(paths.exposure, { week });
  return (
    <main>
      <div className="heading">
        <h1>Exposure</h1>
        <ReloadButton reloading={reloading} reload={reload} />
      </div>
      <Loaded
        report={report}
        back={week === undefined ? undefined : { href: links.exposure(), text: "Show this week" }}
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
              to={links.exposure}
            />
            <Lines lines={page.remarks} />
            {page.sections.map((section) => (
              <section key={section.title}>
                <h2>{section.title}</h2>
                <Outline items={section.items} />
              </section>
            ))}
            <Notes notes={page.notes} />
          </>
        )}
      </Loaded>
    </main>
  );
}
