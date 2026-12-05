import { useEffect, useRef, useState } from "react";
import type { Alert } from "./api";

/** Уведомления браузера для админа компании: всплывают, даже если вкладка свёрнута. Без аккаунтов. */

const supported = () =>
  typeof window !== "undefined" && "Notification" in window;

export function useNotifyPermission() {
  const [state, setState] = useState<NotificationPermission | "unsupported">(
    supported() ? Notification.permission : "unsupported",
  );
  const ask = async () => {
    if (!supported()) return;
    setState(await Notification.requestPermission());
  };
  return { state, ask };
}

const key = (a: Alert) => `${a.kind}:${a.run_id}:${a.text}`;

/** Новое предупреждение (не может продолжать, задерживается, нет GPS) — уведомление браузера. */
export function useAlertNotifications(alerts: Alert[] | undefined) {
  const seen = useRef<Set<string> | null>(null);
  useEffect(() => {
    if (!alerts) return;
    if (seen.current === null) {
      seen.current = new Set(alerts.map(key)); // то, что уже на экране при открытии, — не дублируем
      return;
    }
    for (const a of alerts) {
      if (seen.current.has(key(a))) continue;
      seen.current.add(key(a));
      if (supported() && Notification.permission === "granted") {
        const n = new Notification("HomeWay", { body: a.text, tag: key(a) });
        n.onclick = () => {
          window.focus();
          window.location.assign("/shift");
        };
      }
    }
  }, [alerts]);
}
