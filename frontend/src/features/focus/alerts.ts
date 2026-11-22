"use client";

/** In-page alerts for the focus timer: a short chime, plus a system notification when the
 * user allowed them (useful when the tab is in the background). Phase 6 brings real
 * notifications; this is deliberately small. */

export function notificationsSupported(): boolean {
  return typeof window !== "undefined" && "Notification" in window;
}

export function notificationsAllowed(): boolean {
  return notificationsSupported() && Notification.permission === "granted";
}

export async function askForNotifications(): Promise<boolean> {
  if (!notificationsSupported()) return false;
  if (Notification.permission === "default") await Notification.requestPermission();
  return Notification.permission === "granted";
}

function chime() {
  try {
    const Ctx =
      window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    [0, 0.18].forEach((delay, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = i ? 880 : 660;
      gain.gain.setValueAtTime(0.0001, ctx.currentTime + delay);
      gain.gain.exponentialRampToValueAtTime(0.2, ctx.currentTime + delay + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + delay + 0.4);
      osc.connect(gain).connect(ctx.destination);
      osc.start(ctx.currentTime + delay);
      osc.stop(ctx.currentTime + delay + 0.45);
    });
    setTimeout(() => void ctx.close(), 1000);
  } catch {
    // Audio can be blocked until the user interacts with the page; the toast still shows.
  }
}

export function alertUser(title: string, body: string) {
  chime();
  if (notificationsAllowed() && document.visibilityState !== "visible") {
    try {
      new Notification(title, { body, tag: "focus-timer" });
    } catch {
      // Some browsers only allow notifications from a service worker.
    }
  }
}
