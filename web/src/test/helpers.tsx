import { render } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

export function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

export function renderWithQuery(ui: ReactNode, path = "/") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, client };
}

/**
 * Подменённый fetch: маршрут «METHOD /path» → ответ. Неизвестный запрос — ошибка теста.
 * Возвращает mock, по которому видно, что и с каким телом отправлялось.
 */
export function routeFetch(
  routes: Record<string, unknown | ((body: unknown) => unknown)>,
) {
  const mock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace("/api/v1", "").split("?")[0];
    const key = `${init?.method ?? "GET"} ${path}`;
    if (!(key in routes)) throw new Error(`Неожиданный запрос: ${key}`);
    const route = routes[key];
    const body =
      typeof init?.body === "string" ? JSON.parse(init.body) : init?.body;
    const result = typeof route === "function" ? route(body) : route;
    return result instanceof Response ? result : json(200, result);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

/** Тело запроса key из истории вызовов routeFetch. */
export function sentBody(
  mock: ReturnType<typeof routeFetch>,
  key: string,
): unknown {
  const [method, path] = key.split(" ");
  const call = mock.mock.calls.find(
    ([url, init]) =>
      (init?.method ?? "GET") === method &&
      url.replace("/api/v1", "").split("?")[0] === path,
  );
  if (!call) throw new Error(`Запрос не отправлялся: ${key}`);
  const init = call[1];
  return typeof init?.body === "string" ? JSON.parse(init.body) : init?.body;
}
