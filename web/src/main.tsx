import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";
// Loaded first of all, so the browser's offer to install the app is caught when it comes.
import "./install";
import "./styles.css";

const root = document.getElementById("root");
if (root === null) throw new Error("index.html has no #root element");
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

// The service worker lets the app install to the home screen and open without the
// service. Browsers only allow one on https or on localhost. It is left out of
// `npm run dev`, where a kept copy of the app would hide a change.
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    void navigator.serviceWorker.register("/sw.js");
  });
}
