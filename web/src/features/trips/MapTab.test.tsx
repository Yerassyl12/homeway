import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderWithQuery, routeFetch } from "../../test/helpers";
import { MapTab } from "./MapTab";
import { age, color } from "./positions";

vi.mock("../../components/MapView", () => ({
  MapView: ({
    markers,
  }: {
    markers: { id: string; label: string; color: string }[];
  }) => (
    <ul aria-label="карта">
      {markers.map((m) => (
        <li key={m.id} data-color={m.color}>
          {m.label}
        </li>
      ))}
    </ul>
  ),
}));

const D = "2026-12-04";
const p = (id: string, name: string, age_s: number, on_shift = true) => ({
  driver_id: id,
  full_name: name,
  lat: 43.25,
  lon: 76.92,
  at: "",
  age_s,
  on_shift,
});

describe("MapTab", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("cars on the map, what they do, lost GPS in red", async () => {
    routeFetch({
      [`GET /shifts/${D}/positions`]: [
        p("d1", "Ержан", 5),
        p("d2", "Самат", 300),
        p("d3", "Болат", 4000, false),
      ],
      [`GET /shifts/${D}/live`]: {
        runs: [
          {
            driver_id: "d1",
            trip_id: "t",
            run_id: "r",
            step: "driving",
            people: [],
          },
        ],
        alerts: [],
        not_seen: [],
      },
    });
    renderWithQuery(<MapTab date={D} />);
    expect(await screen.findByText("везёт")).toBeInTheDocument();
    expect(screen.getByText("5 мин назад — GPS пропал")).toBeInTheDocument();
    expect(screen.getByText("смена окончена")).toBeInTheDocument();
    const map = screen.getByRole("list", { name: "карта" });
    expect(map.querySelectorAll("li")).toHaveLength(3);
  });

  it("colors and ages", () => {
    expect(color(p("a", "", 10))).toBe("#1f6feb");
    expect(color(p("a", "", 121))).toBe("#c93c37");
    expect(color(p("a", "", 10, false))).toBe("#8a94a3");
    expect([age(9), age(61), age(7200)]).toEqual([
      "9 с назад",
      "1 мин назад",
      "2 ч назад",
    ]);
  });
});
