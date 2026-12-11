import { paths } from "./api";
import { Lines, Loaded, Notes, Outline, PricesBar } from "./components";
import type { PromosPage as Promos } from "./types";
import { useReport } from "./useReport";

/**
 * The best use of each promotion in the promotions file. Opening the page shows what the
 * prices last read allow. Prices are only read when the button is pressed.
 */
export function PromosPage() {
  const { report, acting, actionError, act } = useReport<Promos>(paths.promos);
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
                act(paths.promoPrices);
              }}
            />
            <Outline items={page.promotions} />
            <Lines lines={page.remarks} />
            <Notes notes={page.notes} />
          </>
        )}
      </Loaded>
    </main>
  );
}
