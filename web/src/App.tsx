import { Dashboard } from "./Dashboard";
import { LeaguePage } from "./LeaguePage";
import { links, parse, useHash } from "./router";
import type { Route } from "./router";
import { SettingsPage } from "./SettingsPage";

function Page({ route }: { route: Route }) {
  switch (route.page) {
    case "dashboard":
      return <Dashboard />;
    case "league":
      // The key starts the page afresh when the league or the tab changes.
      return (
        <LeaguePage
          key={`${route.leagueId}/${route.tab}`}
          leagueId={route.leagueId}
          tab={route.tab}
        />
      );
    case "settings":
      return <SettingsPage />;
    case "unknown":
      return (
        <main>
          <h1>Page not found</h1>
          <p>
            <a href={links.dashboard}>Back to your leagues</a>
          </p>
        </main>
      );
  }
}

export function App() {
  const route = parse(useHash());
  return (
    <>
      <header className="bar">
        <a className="brand" href={links.dashboard}>
          Sports Tools
        </a>
        <nav aria-label="Main">
          <a href={links.dashboard} aria-current={route.page === "dashboard" ? "page" : undefined}>
            Leagues
          </a>
          <a href={links.settings} aria-current={route.page === "settings" ? "page" : undefined}>
            Settings
          </a>
        </nav>
      </header>
      <Page route={route} />
    </>
  );
}
