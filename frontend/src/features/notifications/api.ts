"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";

export type AppNotification = S["NotificationOut"];
export type Prefs = S["PrefsOut"];
export type PrefsPatch = S["PrefsIn"];

export function useNotifications() {
  return useQuery({
    queryKey: ["notifications"],
    queryFn: () => unwrap(api.GET("/api/v1/notifications", { params: { query: { limit: 30 } } })),
    // The bell stays fresh without a socket: every minute, and when the tab regains focus.
    refetchInterval: 60_000,
  });
}

export function useNotificationMutations() {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries({ queryKey: ["notifications"] });
  return {
    read: useMutation({
      mutationFn: (id: string) =>
        unwrap(api.POST("/api/v1/notifications/{notification_id}/read", { params: { path: { notification_id: id } } })),
      onSuccess: done,
    }),
    readAll: useMutation({ mutationFn: () => unwrap(api.POST("/api/v1/notifications/read-all")), onSuccess: done }),
  };
}

export function usePrefs() {
  return useQuery({ queryKey: ["notification-prefs"], queryFn: () => unwrap(api.GET("/api/v1/notifications/prefs")) });
}

export function usePrefsMutations() {
  const qc = useQueryClient();
  const done = () =>
    Promise.all(["notification-prefs", "notification-devices"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
  return {
    save: useMutation({
      mutationFn: (body: PrefsPatch) => unwrap(api.PATCH("/api/v1/notifications/prefs", { body })),
      onSuccess: (p) => qc.setQueryData(["notification-prefs"], p),
    }),
    test: useMutation({
      mutationFn: (channel: "push" | "email") => unwrap(api.POST("/api/v1/notifications/test", { body: { channel } })),
      onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
    }),
    subscribe: useMutation({
      mutationFn: async (vapidKey: string) => {
        const sub = await subscribeBrowser(vapidKey);
        return unwrap(api.POST("/api/v1/notifications/devices", { body: sub }));
      },
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) =>
        unwrap(api.DELETE("/api/v1/notifications/devices/{device_id}", { params: { path: { device_id: id } } })),
      onSuccess: done,
    }),
  };
}

export function useDevices() {
  return useQuery({
    queryKey: ["notification-devices"],
    queryFn: () => unwrap(api.GET("/api/v1/notifications/devices")),
  });
}

export function pushSupported(): boolean {
  return (
    typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window
  );
}

/** VAPID public keys are base64url; the Push API wants the raw bytes. */
export function urlBase64ToBytes(base64: string): Uint8Array<ArrayBuffer> {
  const padded = (base64 + "=".repeat((4 - (base64.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(padded);
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

/** Ask permission, register the service worker, and subscribe this browser. */
export async function subscribeBrowser(vapidKey: string): Promise<S["SubscriptionIn"]> {
  if (!pushSupported()) throw new Error("This browser doesn't support push notifications.");
  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw new Error("Notifications are blocked for this site in the browser settings.");
  const reg = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  const sub =
    (await reg.pushManager.getSubscription()) ??
    (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToBytes(vapidKey) }));
  const json = sub.toJSON() as { endpoint: string; keys: { p256dh: string; auth: string } };
  return { endpoint: json.endpoint, keys: json.keys };
}
