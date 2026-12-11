import { useSyncExternalStore } from "react";

// Installing the app to the home screen. Chrome, Edge and Android's browsers offer it
// through an event, which has to be caught when it fires and kept until a button is
// pressed, so this file listens from the moment the app starts. Safari has no such event:
// there the Share menu does it, and the settings page says how.

/** The browser's offer to install the app. It can be taken up once. */
interface InstallOffer extends Event {
  prompt: () => Promise<unknown>;
}

export interface Install {
  /** Whether the browser has offered to install the app, so a button can do it. */
  canInstall: boolean;
  /** Whether the app is installed, or is running as an installed app now. */
  installed: boolean;
}

/** Whether the app was opened from the home screen, in a window of its own. */
export function standalone(): boolean {
  // matchMedia is missing in some test environments, and `standalone` is Safari's own.
  const display =
    typeof window.matchMedia === "function" &&
    window.matchMedia("(display-mode: standalone)").matches;
  return display || (navigator as Navigator & { standalone?: boolean }).standalone === true;
}

let offer: InstallOffer | null = null;
let state: Install = { canInstall: false, installed: standalone() };
const watchers = new Set<() => void>();

function set(next: Install): void {
  state = next;
  for (const changed of watchers) changed();
}

window.addEventListener("beforeinstallprompt", (event) => {
  // The browser would show its own banner. The button on the settings page stands in.
  event.preventDefault();
  offer = event as InstallOffer;
  set({ ...state, canInstall: true });
});

window.addEventListener("appinstalled", () => {
  offer = null;
  set({ canInstall: false, installed: true });
});

/** Show the browser's install prompt. The offer is spent whatever the answer. */
export async function install(): Promise<void> {
  const taken = offer;
  if (taken === null) return;
  offer = null;
  set({ ...state, canInstall: false });
  await taken.prompt();
}

function subscribe(changed: () => void): () => void {
  watchers.add(changed);
  return () => {
    watchers.delete(changed);
  };
}

export function useInstall(): Install & { install: () => Promise<void> } {
  const { canInstall, installed } = useSyncExternalStore(subscribe, () => state);
  return { canInstall, installed, install };
}
