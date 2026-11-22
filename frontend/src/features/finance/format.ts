"use client";

import { useCallback, useSyncExternalStore } from "react";

const MASK = "₹ ••••";

/** "₹1,23,456" (Indian grouping); paise shown only when there are any. */
export function fmtINR(paise: number, opts: { hidden?: boolean; sign?: boolean; compact?: boolean } = {}): string {
  if (opts.hidden) return MASK;
  const rupees = paise / 100;
  const abs = Math.abs(rupees);
  let body: string;
  if (opts.compact && abs >= 1_00_000) {
    body = abs >= 1_00_00_000 ? `${trim(abs / 1_00_00_000)} Cr` : `${trim(abs / 1_00_000)} L`;
  } else {
    body = abs.toLocaleString("en-IN", {
      minimumFractionDigits: abs % 1 ? 2 : 0,
      maximumFractionDigits: 2,
    });
  }
  const sign = rupees < 0 ? "−" : opts.sign && rupees > 0 ? "+" : "";
  return `${sign}₹${body}`;
}

function trim(n: number): string {
  return String(Math.round(n * 100) / 100);
}

/** Rupees typed by hand ("1,250.5", "₹ 499") to paise; null when it isn't a positive amount. */
export function parseRupees(text: string): number | null {
  const t = text.replace(/[₹,\s]/g, "");
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return null;
  const paise = Math.round(Number(t) * 100);
  return paise > 0 ? paise : null;
}

/** Like parseRupees, but allows zero and a leading minus (an opening balance). */
export function parseSignedRupees(text: string): number | null {
  const t = text.replace(/[₹,\s]/g, "").replace("−", "-");
  if (!t) return 0;
  if (!/^-?\d+(\.\d{1,2})?$/.test(t)) return null;
  return Math.round(Number(t) * 100);
}

/** "Nov 2026" from a month's first day ("2026-11-01"). */
export function monthLabel(isoDay: string, short = false): string {
  const [y, m] = isoDay.split("-").map(Number);
  const d = new Date(Date.UTC(y!, m! - 1, 1));
  return d.toLocaleDateString("en-IN", { month: "short", year: short ? undefined : "numeric", timeZone: "UTC" });
}

/** "22 Nov" from a local day ("2026-11-22"); the day is already local, so no zone maths. */
export function dayLabel(isoDay: string): string {
  const [y, m, d] = isoDay.split("-").map(Number);
  return new Date(Date.UTC(y!, m! - 1, d!)).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

export const ACCOUNT_KIND_LABEL: Record<string, string> = {
  bank: "Bank",
  cash: "Cash",
  card: "Credit card",
  wallet: "Wallet",
  investment: "Investment",
};

export const CADENCE_LABEL: Record<string, string> = { weekly: "week", monthly: "month", yearly: "year" };

// --- "hide amounts" ---------------------------------------------------------------------
// A per-device preference (for using the app in public), kept in localStorage.

const KEY = "finance.hideAmounts";
const listeners = new Set<() => void>();

function read(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export function setHideAmounts(hidden: boolean) {
  try {
    window.localStorage.setItem(KEY, hidden ? "1" : "0");
  } catch {
    // private mode: the toggle still works for this page view
  }
  memory = hidden;
  listeners.forEach((l) => l());
}

let memory: boolean | null = null;

export function useHideAmounts(): [boolean, (hidden: boolean) => void] {
  const hidden = useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => memory ?? read(),
    () => false,
  );
  return [hidden, useCallback((h: boolean) => setHideAmounts(h), [])];
}

/** A money formatter that honours "hide amounts". */
export function useMoney() {
  const [hidden] = useHideAmounts();
  return useCallback(
    (paise: number, opts: { sign?: boolean; compact?: boolean } = {}) => fmtINR(paise, { ...opts, hidden }),
    [hidden],
  );
}
