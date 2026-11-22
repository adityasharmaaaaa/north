"use client";

import { useState } from "react";

import { Field, Input, Select } from "@/components/ui/input";

import { RECURRENCE_PRESETS } from "./options";

/** Preset repeat rules, plus a raw RRULE for anything else. */
export function RecurrenceField({
  id,
  value,
  onChange,
}: {
  id: string;
  value: string;
  onChange: (rule: string) => void;
}) {
  const isPreset = RECURRENCE_PRESETS.some((p) => p.value === value);
  const [custom, setCustom] = useState(!isPreset);
  return (
    <Field id={id} label="Repeat" hint={custom ? "RFC 5545 RRULE, e.g. FREQ=WEEKLY;BYDAY=MO,WE" : undefined}>
      <Select
        id={id}
        value={custom ? "__custom" : value}
        onChange={(e) => {
          if (e.target.value === "__custom") {
            setCustom(true);
          } else {
            setCustom(false);
            onChange(e.target.value);
          }
        }}
      >
        {RECURRENCE_PRESETS.map((p) => (
          <option key={p.value} value={p.value}>
            {p.label}
          </option>
        ))}
        <option value="__custom">Custom rule…</option>
      </Select>
      {custom ? (
        <Input
          aria-label="Custom recurrence rule"
          value={value}
          placeholder="FREQ=WEEKLY;BYDAY=MO,WE"
          onChange={(e) => onChange(e.target.value)}
        />
      ) : null}
    </Field>
  );
}
