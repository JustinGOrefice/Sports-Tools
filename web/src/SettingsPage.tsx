import { paths } from "./api";
import { Loaded, Prose } from "./components";
import { useInstall } from "./install";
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
          <Prose text={credit} />
        </p>
      ))}
      <p className="soft">
        The tool reads your leagues and changes nothing in them. Every lineup change and
        waiver claim is yours to make in Sleeper.
      </p>
    </>
  );
}

/** Putting the app on this device's home screen. It needs nothing from the service. */
function InstallSection() {
  const { canInstall, offered, installed, offers, install } = useInstall();
  return (
    <section>
      <h2>Install</h2>
      {installed ? (
        <p>Installed on this device.</p>
      ) : canInstall ? (
        <p>
          <button
            type="button"
            onClick={() => {
              void install();
            }}
          >
            Install on this device
          </button>
        </p>
      ) : (
        <>
          {offers && !offered ? (
            // The button waits for the browser's offer. Say why none has come. After a
            // prompt that was turned down, one did, so only the steps are given.
            <p>
              This browser has not offered to install the app on this page. It does not once
              the app is installed on this device, so look for Sports Tools among your apps. If
              it is not there:
            </p>
          ) : (
            <p>To put the app on a home screen:</p>
          )}
          <ul>
            <li>iPhone or iPad: in Safari, tap Share, then Add to Home Screen.</li>
            <li>Android: open the browser&apos;s menu, then tap Install app or Add to Home screen.</li>
            <li>
              A computer: Chrome shows an install icon at the right of the address bar, and an
              install entry in its menu under Cast, save, and share. Edge has one in its menu
              under Apps.
            </li>
          </ul>
          <p className="soft">
            A phone needs the service on https to install the app. Over plain http it only
            gets a shortcut that opens in the browser.
          </p>
        </>
      )}
    </section>
  );
}

export function SettingsPage() {
  const { report } = useReport<Settings>(paths.settings);
  return (
    <main>
      <h1>Settings</h1>
      <Loaded report={report} loading="Loading.">
        {(settings) => <Details settings={settings} />}
      </Loaded>
      <InstallSection />
    </main>
  );
}
