import { TZDate } from "@date-fns/tz";
import { addDays, format, formatDistanceToNowStrict, isSameDay } from "date-fns";

/** Every user-facing date/time is rendered in the user's timezone, not the browser's. */
export function inZone(iso: string | Date, tz: string): TZDate {
  return new TZDate(typeof iso === "string" ? new Date(iso) : iso, tz);
}

export function fmtTime(iso: string, tz: string): string {
  return format(inZone(iso, tz), "HH:mm");
}

export function fmtDate(iso: string, tz: string, pattern = "EEE d MMM"): string {
  return format(inZone(iso, tz), pattern);
}

/** "Today 14:00", "Tomorrow", "Fri 21 Nov" … relative to now in tz. */
export function fmtDue(iso: string, tz: string, allDay: boolean): string {
  const d = inZone(iso, tz);
  const now = TZDate.tz(tz);
  const time = allDay ? "" : ` ${format(d, "HH:mm")}`;
  if (isSameDay(d, now)) return `Today${time}`;
  if (isSameDay(d, addDays(now, 1))) return `Tomorrow${time}`;
  if (isSameDay(d, addDays(now, -1))) return `Yesterday${time}`;
  const pattern = d.getFullYear() === now.getFullYear() ? "EEE d MMM" : "d MMM yyyy";
  return `${format(d, pattern)}${time}`;
}

export function fmtRelative(iso: string): string {
  return formatDistanceToNowStrict(new Date(iso), { addSuffix: true });
}

/** yyyy-MM-dd of `iso` (or now) in tz. */
export function localDate(tz: string, iso?: string): string {
  return format(iso ? inZone(iso, tz) : TZDate.tz(tz), "yyyy-MM-dd");
}

/** Convert a `datetime-local` input value (wall clock in tz) to an ISO instant. */
export function localInputToIso(value: string, tz: string): string {
  const [date, time = "00:00"] = value.split("T");
  const [y, m, d] = (date ?? "").split("-").map(Number);
  const [hh, mm] = time.split(":").map(Number);
  // TZDate#toISOString keeps the zone offset; normalise to a UTC instant.
  return new Date(new TZDate(y!, m! - 1, d!, hh ?? 0, mm ?? 0, tz).getTime()).toISOString();
}

/** ISO instant → `datetime-local` input value in tz. */
export function isoToLocalInput(iso: string, tz: string): string {
  return format(inZone(iso, tz), "yyyy-MM-dd'T'HH:mm");
}

export function greeting(hour: number): string {
  if (hour < 5) return "Good night";
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
