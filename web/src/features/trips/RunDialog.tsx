import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../../api/client";
import { t } from "../../strings";
import { time } from "../plan/time";
import {
  fixDrop,
  runPhoto,
  setStep,
  tripLink,
  type Action,
  type LiveRun,
} from "./api";

const r = t.runs;

function Photo({ runId }: { runId: string }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let objectUrl: string | null = null;
    let cancelled = false;
    runPhoto(runId).then(
      (blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      },
      () => undefined,
    );
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [runId]);
  return url ? <img className="run-photo" src={url} alt={r.photo} /> : null;
}

const ACTIONS: Action[] = ["head", "arrive", "depart", "finish", "nobody"];

/** Управление рейсом: админ компании ставит любой шаг, без таймера и фото. */
export function RunDialog({
  date,
  label,
  stops,
  run,
  onClose,
}: {
  date: string;
  label: string;
  stops: { item_id: string; full_name: string }[];
  run: LiveRun;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  // null — админ отметки не трогал: показываем то, что пришло от водителя.
  const [edited, setEdited] = useState<string[] | null>(null);
  const came = edited ?? run.people.filter((p) => p.came).map((p) => p.item_id);
  const step = useMutation({
    mutationFn: (action: Action) => setStep(run.trip_id, action, edited),
    onSuccess: () => setEdited(null),
    onSettled: async () => {
      await queryClient.invalidateQueries({ queryKey: ["live", date] });
      await queryClient.invalidateQueries({ queryKey: ["plan", date] });
      await queryClient.invalidateQueries({
        queryKey: ["recommendations", date],
      });
    },
  });
  const [copied, setCopied] = useState(false);
  const drop = useMutation({
    mutationFn: (itemId: string) => fixDrop(run.trip_id, itemId, true),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: ["live", date] }),
  });
  const copy = useMutation({
    mutationFn: async () => {
      const { url } = await tripLink(run.trip_id);
      await navigator.clipboard.writeText(url);
    },
    onSuccess: () => setCopied(true),
  });
  const times: [string, string | null][] = [
    [r.times.heading, run.heading_at],
    [r.times.waiting, run.arrived_at],
    [r.times.driving, run.departed_at],
    [r.times.done, run.finished_at],
  ];
  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={label}
    >
      <div className="card modal modal-wide">
        <h2>{label}</h2>
        <p>
          {r.now}: <strong>{r.step[run.step ?? "planned"]}</strong>{" "}
          {run.by_admin && <span className="badge badge-off">{r.byAdmin}</span>}
        </p>
        <ul className="run-times">
          {times.map(([name, at]) => (
            <li key={name}>
              {name}: {at ? time(at) : "—"}
            </li>
          ))}
        </ul>
        {run.has_photo && <Photo runId={run.run_id} />}
        <fieldset className="checklist">
          <legend>{r.whoCame}</legend>
          {stops.map((s) => {
            const person = run.people.find((p) => p.item_id === s.item_id);
            const known = person?.came ?? null;
            return (
              <label key={s.item_id} className="checkbox">
                <input
                  type="checkbox"
                  checked={came.includes(s.item_id)}
                  onChange={() =>
                    setEdited(
                      came.includes(s.item_id)
                        ? came.filter((i) => i !== s.item_id)
                        : [...came, s.item_id],
                    )
                  }
                />
                {s.full_name}
                {known === null && edited === null && (
                  <span className="muted small"> {r.unmarked}</span>
                )}
                {person?.dropped_at && (
                  <span className="muted small">
                    {" "}
                    {r.droppedAt(
                      time(person.dropped_at),
                      r.dropSource[person.drop_source ?? "gps"],
                    )}
                  </span>
                )}
                {person?.drop_source === "unconfirmed" && (
                  <>
                    <span className="warn small"> {r.unconfirmed}</span>
                    <button
                      type="button"
                      className="btn btn-small"
                      disabled={drop.isPending}
                      onClick={(e) => {
                        e.preventDefault();
                        drop.mutate(s.item_id);
                      }}
                    >
                      {r.markDropped}
                    </button>
                  </>
                )}
              </label>
            );
          })}
        </fieldset>
        {step.error && (
          <p className="error" role="alert">
            {step.error instanceof ApiError
              ? step.error.message
              : t.common.error}
          </p>
        )}
        <div className="plan-actions">
          {ACTIONS.map((a) => (
            <button
              key={a}
              type="button"
              className={`btn ${a === "finish" ? "btn-primary" : a === "nobody" ? "btn-danger" : ""}`}
              disabled={step.isPending}
              onClick={() =>
                (a !== "nobody" ||
                  window.confirm(t.plan.confirmNobody(label))) &&
                step.mutate(a)
              }
            >
              {r.action[a]}
            </button>
          ))}
          <button
            type="button"
            className="btn"
            disabled={step.isPending || run.step === null}
            onClick={() => step.mutate("back")}
          >
            {r.action.back}
          </button>
        </div>
        <div className="modal-actions">
          {copied && <span className="ok">{r.copied}</span>}
          {copy.error && <span className="error">{t.common.error}</span>}
          <button
            type="button"
            className="btn"
            disabled={copy.isPending}
            onClick={() => copy.mutate()}
          >
            {r.copyLink}
          </button>
          <button type="button" className="btn" onClick={onClose}>
            {t.drivers.close}
          </button>
        </div>
      </div>
    </div>
  );
}
