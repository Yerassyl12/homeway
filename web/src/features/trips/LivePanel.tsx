import { useMutation, useQueryClient } from "@tanstack/react-query";
import { t } from "../../strings";
import { resolveStop, type Live } from "./api";

/** Что требует внимания админа прямо сейчас. */
export function LivePanel({ date, live }: { date: string; live: Live }) {
  const queryClient = useQueryClient();
  const resolve = useMutation({
    mutationFn: resolveStop,
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: ["live", date] }),
  });
  return (
    <>
      {live.alerts.length > 0 && (
        <section className="card side-card" aria-label={t.runs.attention}>
          <h3>{t.runs.attention}</h3>
          {live.alerts.map((a) => (
            <div key={a.kind + a.run_id + a.text} className="live-alert">
              <span className={a.kind === "stopped" ? "error" : "warn"}>
                {a.text}
              </span>
              {a.kind === "stopped" && (
                <button
                  type="button"
                  className="btn btn-small"
                  disabled={resolve.isPending}
                  onClick={() => resolve.mutate(a.run_id)}
                >
                  {t.runs.resolved}
                </button>
              )}
            </div>
          ))}
        </section>
      )}
      {live.not_seen.length > 0 && (
        <p className="warn">{t.runs.notSeen(live.not_seen.join(", "))}</p>
      )}
    </>
  );
}
