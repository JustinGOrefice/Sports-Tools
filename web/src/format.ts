import type { Player } from "./types";

export function points(value: number): string {
  return value.toFixed(1);
}

/** A change in points with its sign, such as "+3.5". */
export function signed(value: number): string {
  return `${value >= 0 ? "+" : ""}${value.toFixed(1)}`;
}

/** Position, team and game on one line, such as "QB · KC · vs DAL". */
export function details(player: Player): string {
  const game =
    player.game === "" || player.game === "bye" || player.game.startsWith("@")
      ? player.game
      : `vs ${player.game}`;
  return [player.position, player.team, game].filter((part) => part).join(" · ");
}

/** A player as the reports name him, such as "Tad Ender (TE, DET)". */
export function describe(player: Player): string {
  const where = [player.position, player.team].filter((part) => part).join(", ");
  return where ? `${player.name} (${where})` : player.name;
}

export function plural(count: number, one: string, many: string): string {
  return `${String(count)} ${count === 1 ? one : many}`;
}
