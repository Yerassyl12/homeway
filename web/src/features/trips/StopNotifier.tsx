import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { t } from "../../strings";
import { todayShift } from "../shift/api";
import { getLive } from "./api";
import { useAlertNotifications, useNotifyPermission } from "./browserNotify";

/** «Не могу продолжать» видно на любой странице, пока админ не решит вопрос. */
export function StopNotifier() {
  const date = todayShift();
  const live = useQuery({
    queryKey: ["live", date],
    queryFn: () => getLive(date),
    refetchInterval: 15_000,
    retry: false,
  });
  useAlertNotifications(live.data?.alerts);
  const permission = useNotifyPermission();
  const stopped = live.data?.alerts?.filter((a) => a.kind === "stopped") ?? [];
  const ask =
    permission.state === "default" ? (
      <div className="notify-ask">
        <span>{t.runs.notifyAsk}</span>
        <button
          type="button"
          className="btn btn-small"
          onClick={() => void permission.ask()}
        >
          {t.runs.notifyOn}
        </button>
      </div>
    ) : null;
  if (stopped.length === 0) return ask;
  return (
    <>
      {ask}
      <div className="stop-banner" role="alert">
        {stopped.map((a) => (
          <div key={a.run_id}>{a.text}</div>
        ))}
        <Link className="btn btn-small" to="/shift">
          {t.runs.open}
        </Link>
      </div>
    </>
  );
}
