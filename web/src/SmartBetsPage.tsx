import { paths } from "./api";
import { Lines, Loaded, Notes, Outline, PricesBar } from "./components";
import type { SmartBetsPage as SmartBets } from "./types";
import { useReport } from "./useReport";

/**
 * Bets whose price beats the market's fair price. Opening the page shows what the prices
 * last read allow. Prices are only read when the button is pressed. The notes always end
 * with the service's line on betting within your means, so they are always shown.
 */
export function SmartBetsPage() {
  const { report, acting, actionError, act } = useReport<SmartBets>(paths.smartBets);
  return (
    <main>
      <Loaded report={report} loading="Loading.">
        {(page) => (
          <>
            <h1>{page.heading}</h1>
            <PricesBar
              prices={page.prices}
              reading={acting}
              error={actionError}
              read={() => {
                act(paths.smartBetPrices);
              }}
            />
            <Lines lines={page.summary} />
            <Outline items={page.bets} />
            <Notes notes={page.notes} />
          </>
        )}
      </Loaded>
    </main>
  );
}
