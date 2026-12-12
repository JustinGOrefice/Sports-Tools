import { paths } from "./api";
import {
  Card,
  DataTable,
  Figures,
  Lines,
  Loaded,
  Notes,
  PlayerName,
  Prose,
  ReloadButton,
  Tag,
  WeekPicker,
} from "./components";
import { describe, points, signed } from "./format";
import { links } from "./router";
import type { LeagueTab } from "./router";
import type {
  BenchCall,
  Call,
  Change,
  League,
  Lineup,
  LineupPage,
  Matchup,
  MatchupPage,
  Playoffs,
  PlayoffsPage,
  Race,
  Side,
  Starter,
  Waivers,
  WaiversPage,
} from "./types";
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

/** Who to start and who to sit, with any starters who change slot to make room. */
function ChangeList({ changes }: { changes: Change[] }) {
  return (
    <>
      <ul>
        {changes.map((change) => (
          <li key={change.text}>
            <Prose text={change.text} />
            {change.room.map((step) => (
              // A starter changing slot to make room. He starts either way.
              <div key={step} className="soft">
                <Prose text={step} />
              </div>
            ))}
          </li>
        ))}
      </ul>
      <p className="soft">The tool cannot change your lineup. Make these in Sleeper.</p>
    </>
  );
}

function LineupSection({ lineup }: { lineup: Lineup }) {
  return (
    <>
      <p>
        <strong>
          <Prose text={lineup.summary} />
        </strong>
      </p>
      {lineup.changes.length > 0 && (
        <section>
          <h2>Changes from your current lineup</h2>
          <ChangeList changes={lineup.changes} />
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
          <p>
            <Prose text={waivers.no_move} />
          </p>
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
        {waivers.keeper_note !== null && (
          <p className="soft">
            <Prose text={waivers.keeper_note} />
          </p>
        )}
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

/**
 * A starter and the points his slot counts for. Once his game has kicked off those are not
 * his projection, so they are shown with the engine's words for what they are.
 */
function StarterCard({ starter }: { starter: Starter }) {
  return (
    <Card label={starter.slot} reasons={[]}>
      {starter.player === null ? (
        <span className="name">Nobody</span>
      ) : (
        <PlayerName player={starter.player} />
      )}
      <span className="figures">
        {points(starter.points)}
        {starter.spread !== null && <span className="soft"> ± {points(starter.spread)}</span>}
        {starter.label && (
          <>
            {" · "}
            <strong>{starter.label}</strong>
          </>
        )}
      </span>
    </Card>
  );
}

function SideSection({ side }: { side: Side }) {
  return (
    <section>
      <h2>{side.title}</h2>
      <ul className="cards">
        {side.starters.map((starter, index) => (
          // A league can have two slots of the same name, so the position tells them apart.
          <StarterCard key={`${starter.slot}-${String(index)}`} starter={starter} />
        ))}
      </ul>
    </section>
  );
}

function MatchupSection({ matchup }: { matchup: Matchup }) {
  const [lead = "", ...rest] = matchup.headline;
  return (
    <>
      <p>
        <strong>
          <Prose text={lead} />
        </strong>
      </p>
      <Lines lines={rest} />
      {matchup.cautions.length > 0 && (
        <ul className="soft">
          {matchup.cautions.map((caution) => (
            <li key={caution}>
              <Prose text={caution} />
            </li>
          ))}
        </ul>
      )}
      {matchup.changes.length > 0 && (
        <section>
          <h2>The start/sit changes</h2>
          <ChangeList changes={matchup.changes} />
        </section>
      )}
      <section>
        <h2>A riskier or steadier choice</h2>
        <Lines lines={matchup.risk} />
      </section>
      <SideSection side={matchup.mine} />
      <SideSection side={matchup.theirs} />
    </>
  );
}

function PlayoffsSection({ playoffs }: { playoffs: Playoffs }) {
  const [lead = "", ...rest] = playoffs.headline;
  return (
    <>
      <p>
        <strong>
          <Prose text={lead} />
        </strong>
      </p>
      <Lines lines={rest} />
      {playoffs.cautions.length > 0 && (
        <ul className="soft">
          {playoffs.cautions.map((caution) => (
            <li key={caution}>
              <Prose text={caution} />
            </li>
          ))}
        </ul>
      )}
      {playoffs.table.rows.length > 0 && (
        <section>
          <p>
            <Prose text={playoffs.table_lead} />
          </p>
          <DataTable table={playoffs.table} label={playoffs.table_lead} className="chances" />
        </section>
      )}
    </>
  );
}

function RaceSection({ race }: { race: Race }) {
  const [lead = "", ...rest] = race.headline;
  return (
    <section>
      <p>
        <strong>
          <Prose text={lead} />
        </strong>
      </p>
      <Lines lines={rest} />
      <p>
        <Prose text={race.table_lead} />
      </p>
      <DataTable table={race.table} label={race.table_lead} className="chances" />
    </section>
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

function MatchupTab({ leagueId, week }: TabProps) {
  const { report, reloading, reload } = useReport<MatchupPage>(paths.matchup(leagueId), { week });
  return (
    <Loaded
      report={report}
      back={
        week === undefined ? undefined : { href: links.matchup(leagueId), text: "Show this week" }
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
            to={(chosen) => links.matchup(leagueId, chosen)}
          />
          {page.matchup !== null && <MatchupSection matchup={page.matchup} />}
          {/* Without a team, the line under the heading has said so already. */}
          {page.matchup === null && page.league.team_name !== null && page.skipped !== null && (
            <p>
              <Prose text={page.skipped} />
            </p>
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

/** The chance to win the title. It is always from this week, so there is no week to pick. */
function PlayoffsTab({ leagueId }: { leagueId: string }) {
  const { report, reloading, reload } = useReport<PlayoffsPage>(paths.playoffs(leagueId));
  return (
    <Loaded report={report}>
      {(page) => (
        <>
          <div className="heading">
            <h1>{page.league.name}</h1>
            <ReloadButton reloading={reloading} reload={reload} />
          </div>
          <Team league={page.league} week={page.week} />
          {page.race !== null && <RaceSection race={page.race} />}
          {page.race_skipped !== null && (
            <p>
              <Prose text={page.race_skipped} />
            </p>
          )}
          {page.playoffs !== null && <PlayoffsSection playoffs={page.playoffs} />}
          {/* Without a team, the line under the heading has said so already. */}
          {page.playoffs === null && page.league.team_name !== null && page.skipped !== null && (
            <p>
              <Prose text={page.skipped} />
            </p>
          )}
          <Notes notes={page.notes} />
        </>
      )}
    </Loaded>
  );
}

const TABS: [LeagueTab, string][] = [
  ["lineup", "Lineup"],
  ["matchup", "Matchup"],
  ["waivers", "Waivers"],
  ["playoffs", "Playoffs"],
];

function Tab({ tab, leagueId, week }: TabProps & { tab: LeagueTab }) {
  switch (tab) {
    case "lineup":
      return <LineupTab leagueId={leagueId} week={week} />;
    case "matchup":
      return <MatchupTab leagueId={leagueId} week={week} />;
    case "waivers":
      return <WaiversTab leagueId={leagueId} week={week} />;
    case "playoffs":
      return <PlayoffsTab leagueId={leagueId} />;
  }
}

export function LeaguePage({ leagueId, tab, week }: TabProps & { tab: LeagueTab }) {
  return (
    <main>
      <nav className="tabs" aria-label="League">
        {TABS.map(([name, label]) => (
          <a
            key={name}
            href={links[name](leagueId, week)}
            aria-current={tab === name ? "page" : undefined}
          >
            {label}
          </a>
        ))}
      </nav>
      <Tab tab={tab} leagueId={leagueId} week={week} />
    </main>
  );
}
