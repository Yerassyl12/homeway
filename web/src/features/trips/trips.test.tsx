import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  json,
  renderWithQuery,
  routeFetch,
  sentBody,
} from "../../test/helpers";
import { PlanTab } from "../plan/PlanTab";
import { ContactForm } from "./ContactForm";
import { StopNotifier } from "./StopNotifier";
import { todayShift } from "../shift/api";

const D = "2026-12-01";
const at = "2026-12-01T18:00:00Z";
const stop = (id: string, name: string) => ({
  item_id: id,
  full_name: name,
  eta: at,
});
const plan = {
  id: "p1",
  kind: "final",
  status: "published",
  version: 1,
  built_at: at,
  published_at: at,
  outdated: false,
  can_rebuild: false,
  edits: 0,
  warnings: [],
  uncovered: [],
  drivers: [
    {
      driver_id: "d1",
      full_name: "Ержан",
      promised: null,
      target: null,
      trips_count: 1,
      venues: [],
      trips: [
        {
          id: "t1",
          label: "Алма#1",
          venue_name: "Алма",
          driver_id: "d1",
          arrive_at: at,
          ready_at: at,
          end_at: at,
          distance_m: 1000,
          stops: [stop("a", "Асель"), stop("b", "Болат")],
        },
      ],
    },
  ],
};
const run = {
  trip_id: "t1",
  run_id: "r1",
  step: "driving",
  heading_at: at,
  arrived_at: at,
  departed_at: at,
  finished_at: null,
  has_photo: false,
  by_admin: false,
  people: [
    { item_id: "a", came: true },
    { item_id: "b", came: false },
  ],
};
const stopped = {
  kind: "stopped",
  run_id: "r1",
  text: "Ержан не может продолжать",
};
const live = { runs: [run], alerts: [], not_seen: [] };
const STEP = "POST /plan-trips/t1/step";

function open(l: unknown, more = {}) {
  const mock = routeFetch({
    [`GET /shifts/${D}/plan`]: plan,
    [`GET /shifts/${D}/live`]: l,
    ...more,
  });
  renderWithQuery(<PlanTab date={D} />);
  return mock;
}

describe("live trips", () => {
  beforeEach(() => vi.spyOn(window, "confirm").mockReturnValue(true));
  afterEach(() => vi.unstubAllGlobals());

  it("shows the step and who did not come", async () => {
    open(live);
    expect(await screen.findByText("везёт")).toBeInTheDocument();
    expect(screen.getByText(/Болат \(не вышел\)/)).toBeInTheDocument();
  });

  it("finishing a trip does not touch the driver’s marks", async () => {
    const mock = open(live, {
      [STEP]: () => new Response(null, { status: 204 }),
    });
    await userEvent.click(
      await screen.findByRole("button", { name: "Управлять" }),
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Завершить рейс" }),
    );
    await waitFor(() =>
      expect(sentBody(mock, STEP)).toEqual({ action: "finish", came: null }),
    );
  });

  it("shows GPS drop-offs and fixes an unconfirmed one", async () => {
    const people = [
      {
        item_id: "a",
        came: true,
        dropped_at: "2026-12-01T18:40:00Z",
        drop_source: "gps",
      },
      {
        item_id: "b",
        came: true,
        dropped_at: null,
        drop_source: "unconfirmed",
      },
    ];
    const mock = open(
      { ...live, runs: [{ ...run, step: "done", people }] },
      {
        "POST /plan-trips/t1/people/b/drop": () =>
          new Response(null, { status: 204 }),
      },
    );
    await userEvent.click(
      await screen.findByRole("button", { name: "Управлять" }),
    );
    expect(screen.getByText("— высажен в 23:40 (GPS)")).toBeInTheDocument();
    expect(screen.getByText("— не подтверждено GPS")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Высажен" }));
    await waitFor(() =>
      expect(sentBody(mock, "POST /plan-trips/t1/people/b/drop")).toEqual({
        dropped: true,
      }),
    );
  });

  it("admin marks who came and steps back", async () => {
    const mock = open(live, {
      [STEP]: () => new Response(null, { status: 204 }),
    });
    await userEvent.click(
      await screen.findByRole("button", { name: "Управлять" }),
    );
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByLabelText("Асель")).toBeChecked();
    await userEvent.click(within(dialog).getByLabelText("Болат"));
    await userEvent.click(
      within(dialog).getByRole("button", { name: "Шаг назад" }),
    );
    await waitFor(() =>
      expect(sentBody(mock, STEP)).toEqual({
        action: "back",
        came: ["a", "b"],
      }),
    );
  });

  it('alerts, unconfirmed plan and "resolved"', async () => {
    const mock = open(
      {
        ...live,
        alerts: [
          stopped,
          { kind: "late", run_id: "r1", text: "Самат задерживается" },
        ],
        not_seen: ["Самат"],
      },
      {
        "POST /runs/r1/resolve-stop": () => new Response(null, { status: 204 }),
      },
    );
    expect(await screen.findByText("Самат задерживается")).toBeInTheDocument();
    expect(
      screen.getByText("Ещё не подтвердили план: Самат"),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Решено" }));
    expect(
      mock.mock.calls.some(([u]) =>
        String(u).endsWith("/runs/r1/resolve-stop"),
      ),
    ).toBe(true);
  });

  it('"cannot continue" is visible on every page, delays are not', async () => {
    const late = { kind: "late", run_id: "x", text: "Самат задерживается" };
    routeFetch({
      [`GET /shifts/${todayShift()}/live`]: {
        ...live,
        alerts: [stopped, late],
      },
    });
    renderWithQuery(<StopNotifier />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Ержан не может продолжать",
    );
    expect(screen.queryByText("Самат задерживается")).not.toBeInTheDocument();
  });

  it("browser notification for a new alert, after the admin allows it", async () => {
    const shown: string[] = [];
    class FakeNotification {
      static permission: NotificationPermission = "default";
      static requestPermission = vi.fn(async () => {
        FakeNotification.permission = "granted";
        return "granted" as const;
      });
      onclick: (() => void) | null = null;
      constructor(_title: string, opts: { body: string }) {
        shown.push(opts.body);
      }
    }
    vi.stubGlobal("Notification", FakeNotification);
    let alerts = [stopped];
    routeFetch({
      [`GET /shifts/${todayShift()}/live`]: () =>
        json(200, { ...live, alerts }),
    });
    const { client } = renderWithQuery(<StopNotifier />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Включить" }),
    );
    expect(
      screen.queryByRole("button", { name: "Включить" }),
    ).not.toBeInTheDocument();
    await screen.findByRole("alert");
    expect(shown).toEqual([]); // то, что уже на экране, не дублируем
    alerts = [
      stopped,
      { kind: "late", run_id: "x", text: "Самат задерживается" },
    ];
    await client.invalidateQueries();
    await waitFor(() => expect(shown).toEqual(["Самат задерживается"]));
    vi.unstubAllGlobals();
  });

  it("contact number: warns until it is set", async () => {
    const mock = routeFetch({
      "GET /company/contact": { phone: "+77000000000", placeholder: true },
      "PUT /company/contact": { phone: "+77015551234", placeholder: false },
    });
    renderWithQuery(<ContactForm />);
    expect(await screen.findByText(/Номер ещё не указан/)).toBeInTheDocument();
    const input = screen.getByLabelText("Номер админа для водителей");
    expect(input).toHaveValue("");
    await userEvent.type(input, "87015551234");
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    await waitFor(() =>
      expect(sentBody(mock, "PUT /company/contact")).toEqual({
        phone: "+7 (701) 555-12-34",
      }),
    );
    await waitFor(() =>
      expect(screen.queryByText(/Номер ещё не указан/)).not.toBeInTheDocument(),
    );
  });
});
