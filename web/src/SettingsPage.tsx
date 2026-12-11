import { paths } from "./api";
import { Loaded } from "./components";
import type { Settings } from "./types";
import { useReport } from "./useReport";

function Details({ settings }: { settings: Settings }) {
  return (
    <>
      <dl>
        <dt>Sleeper username</dt>
        <dd>{settings.sleeper_username ?? "Not set"}</dd>
        <dt>Key for The Odds API</dt>
        <dd>{settings.odds_api_key_set ? "Set" : "Not set"}</dd>
        <dt>Version</dt>
        <dd>{settings.version}</dd>
      </dl>
      <p className="soft">
        These are read from the .env file when the service starts. To change one, edit .env
        and start the service again. The key itself is never sent to this page.
      </p>
      <h2>Data</h2>
      {settings.credits.map((credit) => (
        <p key={credit} className="soft">
          {credit}
        </p>
      ))}
      <p className="soft">
        The tool reads your leagues and changes nothing in them. Every lineup change and
        waiver claim is yours to make in Sleeper.
      </p>
    </>
  );
}

export function SettingsPage() {
  const { report } = useReport<Settings>(paths.settings);
  return (
    <main>
      <h1>Settings</h1>
      <Loaded report={report}>{(settings) => <Details settings={settings} />}</Loaded>
    </main>
  );
}
