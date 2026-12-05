import { api, apiBlob } from "../../api/client";

export type Step = "heading" | "waiting" | "driving" | "done" | "cancelled";
export type Action =
  "head" | "arrive" | "depart" | "nobody" | "finish" | "back";

export interface LiveRun {
  driver_id: string | null;
  trip_id: string;
  run_id: string;
  step: Step | null;
  heading_at: string | null;
  arrived_at: string | null;
  departed_at: string | null;
  finished_at: string | null;
  has_photo: boolean;
  by_admin: boolean;
  people: {
    item_id: string;
    came: boolean | null;
    dropped_at?: string | null;
    drop_source?: "gps" | "driver" | "admin" | "unconfirmed" | null;
  }[];
}

export interface Alert {
  kind: "stopped" | "late" | "gps";
  run_id: string;
  text: string;
}

export interface Live {
  runs: LiveRun[];
  alerts: Alert[];
  not_seen: string[];
}

export interface Contact {
  phone: string;
  placeholder: boolean;
}

export const getLive = (date: string) => api<Live>(`/shifts/${date}/live`);

/** came: null — отметки «кто вышел» не менять. */
export const setStep = (
  tripId: string,
  action: Action,
  came: string[] | null,
) =>
  api<void>(`/plan-trips/${tripId}/step`, {
    method: "POST",
    body: { action, came },
  });

export const resolveStop = (runId: string) =>
  api<void>(`/runs/${runId}/resolve-stop`, { method: "POST" });

export const runPhoto = (runId: string) => apiBlob(`/runs/${runId}/photo`);

export const getContact = () => api<Contact>("/company/contact");

export const putContact = (phone: string) =>
  api<Contact>("/company/contact", { method: "PUT", body: { phone } });

export const tripLink = (tripId: string) =>
  api<{ url: string }>(`/plan-trips/${tripId}/link`);

export const fixDrop = (tripId: string, itemId: string, dropped: boolean) =>
  api<void>(`/plan-trips/${tripId}/people/${itemId}/drop`, {
    method: "POST",
    body: { dropped },
  });
