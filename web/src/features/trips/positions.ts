import { api } from "../../api/client";
import { t } from "../../strings";

export interface Position {
  driver_id: string;
  full_name: string;
  lat: number;
  lon: number;
  at: string;
  age_s: number;
  on_shift: boolean;
}

const m = t.map;

export const positions = (date: string) =>
  api<Position[]>(`/shifts/${date}/positions`);

/** Цвет метки: свежая точка — синяя, GPS пропал — красная, смена окончена — серая. */
export function color(p: Position): string {
  if (!p.on_shift) return "#8a94a3";
  return p.age_s > 120 ? "#c93c37" : "#1f6feb";
}

export function age(seconds: number): string {
  if (seconds < 60) return m.secondsAgo(seconds);
  if (seconds < 3600) return m.minutesAgo(Math.floor(seconds / 60));
  return m.hoursAgo(Math.floor(seconds / 3600));
}
