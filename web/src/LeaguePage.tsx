import { paths } from "./api";
import {
  Card,
  Figures,
  Loaded,
  Notes,
  PlayerName,
  ReloadButton,
  Tag,
  WeekPicker,
} from "./components";
import { describe, signed } from "./format";
import { links } from "./router";
import type { BenchCall, Call, League, Lineup, LineupPage, Waivers, WaiversPage } from "./types";
import { useReport } from "./useReport";

function CallCard({ call }: { call: Call }) {
  if (call.player === null) {
    return (
      <Card label={call.slot} changed={call.changed} reasons={call.reasons}>
        <span className="name">Nobody available</span>
      </Card>
    );
  }
  const verdict = call.locked ? "locked" : call.confidence_text;
  return (
    <Card label={call.slot} changed={call.changed} reasons={call.reasons}>
      <PlayerName player={call.player}>
        {call.changed && <Tag kind="new">New</Tag>}
        {call.coin_flip && <Tag kind="flip">Coin flip</Tag>}
      </PlayerName>
      <Figures player={call.player} verdict={verdict} />
    </Card>
  );
}

function BenchCard({ call }: { call: BenchCall }) {
  const reasons = call.verdict ? [`${call.verdict}.`, ...call.reasons] : call.reasons;
  return (
    <Card label="Bench" reasons={reasons}>
      <PlayerName player={call.player}>
        {call.coin_flip && <Tag kind="flip">Coin flip</Tag>}
      </PlayerName>
      <Figures player={call.player} />
    </Card>
  );
}

function LineupSection({ lineup }: { lineup: Lineup }) {
  return (
    <>
      <p>
        <strong>{lineup.summary}</strong>
      </p>
      {lineup.changes.length > 0 && (
        <section>
          <h2>Changes from your current lineup</h2>
          <ul>
            {lineup.changes.map((change) => (
              <li key={change.text}>
                {change.text}
                {change.room.map((step) => (
                  // A starter changing slot to make room. He starts either way.
                  <div key={step} className="soft">
                    {step}
                  </div>
                ))}
              </li>
            ))}
          </ul>
          <p className="soft">The tool cannot change your lineup. Make these in Sleeper.</p>
        </section>
      )}
      <section>
        <h2>Recommended lineup</h2>
        <ul className="cards">
          {lineup.calls.map((call, index) => (
            // A league can have two slots of the same name, so the position tells them apart.
            <CallCard key={`${call.slot}-${String(index)}`} call={call} />
          ))}
        </ul>
      </section>
      {lineup.bench.length > 0 && (
        <section>
          <h2>Bench</h2>
          <ul className="cards">
            {lineup.bench.map((call) => (
              <BenchCard key={call.player.player_id} call={call} />
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function WaiverSection({ waivers }: { waivers: Waivers }) {
  return (
    <>
      <section>
        <h2>{waivers.heading}</h2>
        {waivers.no_move !== null ? (
          <p>{waivers.no_move}</p>
        ) : (
          <>
            <p className="soft">
              The points each move adds to your best lineup, and the probability that it adds
              any.
            </p>
            <ul className="cards">
              {waivers.targets.map((target, index) => (
                <Card
                  key={target.player.player_id}
                  label={`Add ${String(index + 1)}`}
                  reasons={[
                    ...(target.drop ? [`Drop ${describe(target.drop)}.`] : []),
                    ...target.reasons,
                  ]}
                >
                  <PlayerName player={target.player}>
                    {target.trending && <Tag kind="new">Trending</Tag>}
                  </PlayerName>
                  <span className="figures">
                    {signed(target.gain)} points · <strong>{target.chance_text}</strong>
                  </span>
                </Card>
              ))}
            </ul>
          </>
        )}
        {waivers.keeper_note !== null && <p className="soft">{waivers.keeper_note}</p>}
      </section>
      {waivers.watched.length > 0 && (
        <section>
          <h2>Most added on Sleeper and free in this league</h2>
          <ul className="cards">
            {waivers.watched.map((watched) => (
              <Card key={watched.player.player_id} label="Trending" reasons={[watched.note]}>
                <PlayerName player={watched.player} />
                <Figures player={watched.player} />
              </Card>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function Team({ league, week }: { league: League; week: number }) {
  if (league.team_name === null) return <p>You have no team in this league.</p>;
  return (
    <p className="soft">
      {league.team_name}
      {league.record && ` · ${league.record}`} · week {week}
    </p>
  );
}

interface TabProps {
  leagueId: string;
  /** The week the address asks for, or undefined for this week. */
  week: number | undefined;
}

function LineupTab({ leagueId, week }: TabProps) {
  const { report, reloading, reload } = useReport<LineupPage>(paths.lineup(leagueId), { week });
  return (
    <Loaded
      report={report}
      back={week === undefined ? undefined : { href: links.lineup(leagueId), text: "Show this week" }}
    >
      {(page) => (
        <>
          <div className="heading">
            <h1>{page.league.name}</h1>
            <ReloadButton reloading={reloading} reload={reload} />
          </div>
          <Team league={page.league} week={page.week} />
          <WeekPicker
            weeks={page.weeks}
            current={page.current_week}
            week={page.week}
            to={(chosen) => links.lineup(leagueId, chosen)}
          />
          {page.lineup !== null && <LineupSection lineup={page.lineup} />}
          {page.lineup === null && page.league.team_name !== null && (
            <p>This team has no players.</p>
          )}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

function WaiversTab({ leagueId, week }: TabProps) {
  const { report, reloading, reload } = useReport<WaiversPage>(paths.waivers(leagueId), { week });
  return (
    <Loaded
      report={report}
      back={
        week === undefined ? undefined : { href: links.waivers(leagueId), text: "Show this week" }
      }
    >
      {(page) => (
        <>
          <div className="heading">
            <h1>{page.league.name}</h1>
            <ReloadButton reloading={reloading} reload={reload} />
          </div>
          <Team league={page.league} week={page.week} />
          <WeekPicker
            weeks={page.weeks}
            current={page.current_week}
            week={page.week}
            to={(chosen) => links.waivers(leagueId, chosen)}
          />
          {page.waivers !== null && <WaiverSection waivers={page.waivers} />}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

export function LeaguePage({
  leagueId,
  tab,
  week,
}: TabProps & { tab: "lineup" | "waivers" }) {
  return (
    <main>
      <nav className="tabs" aria-label="League">
        <a href={links.lineup(leagueId, week)} aria-current={tab === "lineup" ? "page" : undefined}>
          Lineup
        </a>
        <a
          href={links.waivers(leagueId, week)}
          aria-current={tab === "waivers" ? "page" : undefined}
        >
          Waivers
        </a>
      </nav>
      {tab === "lineup" ? (
        <LineupTab leagueId={leagueId} week={week} />
      ) : (
        <WaiversTab leagueId={leagueId} week={week} />
      )}
    </main>
  );
}
