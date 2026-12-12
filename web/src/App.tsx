import { AlertsPage } from "./AlertsPage";
import { paths } from "./api";
import { BacktestPage } from "./BacktestPage";
import { Prose } from "./components";
import { BetsPage } from "./BetsPage";
import { Dashboard } from "./Dashboard";
import { ExposurePage } from "./ExposurePage";
import { LeaguePage } from "./LeaguePage";
import { PromosPage } from "./PromosPage";
import { ReviewPage } from "./ReviewPage";
import { links, parse, useHash } from "./router";
import type { Route } from "./router";
import { SettingsPage } from "./SettingsPage";
import { SmartBetsPage } from "./SmartBetsPage";
import type { Notice } from "./types";
import { useReport } from "./useReport";

function Page({ route }: { route: Route }) {
  switch (route.page) {
    case "dashboard":
      return <Dashboard week={route.week} />;
    case "alerts":
      return <AlertsPage week={route.week} />;
    case "league":
      // The key starts the page afresh when the league or the tab changes.
      return (
        <LeaguePage
          key={`${route.leagueId}/${route.tab}`}
          leagueId={route.leagueId}
          tab={route.tab}
          week={route.week}
        />
      );
    case "exposure":
      return <ExposurePage week={route.week} />;
    case "review":
      return <ReviewPage tab={route.tab} season={route.season} week={route.week} />;
    case "promos":
      return <PromosPage />;
    case "smart-bets":
      return <SmartBetsPage />;
    case "bets":
      return <BetsPage tab={route.tab} year={route.year} />;
    case "backtest":
      return <BacktestPage />;
    case "settings":
      return <SettingsPage />;
    case "unknown":
      return (
        <main>
          <h1>Page not found</h1>
          <p>
            <a href={links.dashboard()}>Back to your leagues</a>
          </p>
        </main>
      );
  }
}

/**
 * The notice under every page. Its words are the service's, and it is asked for once,
 * when the app opens. Until the service answers there is nothing to show.
 */
function NoticeFooter() {
  const { report } = useReport<Notice>(paths.notice);
  if (report.status !== "ready") return null;
  return (
    <footer className="notice soft">
      {report.data.lines.map((line) => (
        <p key={line}>
          <Prose text={line} />
        </p>
      ))}
    </footer>
  );
}

export function App() {
  const route = parse(useHash());
  // A week chosen on a page that has one is kept on the way to the others.
  const week =
    route.page === "dashboard" ||
    route.page === "alerts" ||
    route.page === "league" ||
    route.page === "exposure"
      ? route.week
      : undefined;
  const pages: [Route["page"], string, string][] = [
    ["dashboard", "Leagues", links.dashboard(week)],
    ["alerts", "Alerts", links.alerts(week)],
    ["exposure", "Exposure", links.exposure(week)],
    ["promos", "Promotions", links.promos],
    ["smart-bets", "Smart bets", links.smartBets],
    ["bets", "Bets", links.bets],
    ["review", "Review", links.review()],
    ["backtest", "Backtest", links.backtest],
    ["settings", "Settings", links.settings],
  ];
  return (
    <>
      <header className="bar">
        <a className="brand" href={links.dashboard()}>
          Sports Tools
        </a>
        <nav aria-label="Main">
          {pages.map(([page, label, href]) => (
            <a key={page} href={href} aria-current={route.page === page ? "page" : undefined}>
              {label}
            </a>
          ))}
        </nav>
      </header>
      <Page route={route} />
      <NoticeFooter />
    </>
  );
}
