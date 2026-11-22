"use client";

import { Info, Wand2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardBody } from "@/components/ui/card";
import { Textarea } from "@/components/ui/input";
import { useAiStatus } from "@/features/goalpilot/api";
import { useTimezone } from "@/features/me/api";
import { errorMessage } from "@/lib/api/client";

import { useCommand, type CommandResult } from "./api";
import { WhatIfResult } from "./what-if";

const EXAMPLES = [
  "Keep Sundays free",
  "Move tomorrow's sessions to the day after",
  "Give me two hours for coding every morning",
  "What if I take two days off this week?",
];

/** Tell the planner what you want in plain words. Changes come back as a proposal to approve;
 * questions come back as a simulation. */
export function CommandBox({ onProposal }: { onProposal: (id: string) => void }) {
  const status = useAiStatus();
  const tz = useTimezone();
  const command = useCommand();
  const [text, setText] = useState("");
  const [result, setResult] = useState<CommandResult | null>(null);
  const configured = status.data?.configured ?? false;

  const submit = () => {
    const value = text.trim();
    if (value.length < 3) return;
    command.mutate(value, {
      onSuccess: (out) => {
        setResult(out);
        if (out.proposal_id) onProposal(out.proposal_id);
      },
      onError: (e) => toast.error(errorMessage(e)),
    });
  };

  return (
    <Card>
      <CardBody className="space-y-3">
        <label htmlFor="planner-command" className="font-display text-base">
          Ask the planner
        </label>
        {status.isSuccess && !configured ? (
          <p className="text-sm text-muted">
            Plain-language commands need the AI key (<code className="text-xs">ANTHROPIC_API_KEY</code>) on the server.
            The what-if form below works without it.
          </p>
        ) : null}
        <form
          className="flex flex-col gap-2 sm:flex-row sm:items-start"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <Textarea
            id="planner-command"
            rows={2}
            maxLength={500}
            placeholder="e.g. I have exams next week, reduce my project workload"
            value={text}
            disabled={!configured}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                submit();
              }
            }}
            className="min-w-0 flex-1"
          />
          <Button type="submit" loading={command.isPending} disabled={!configured || text.trim().length < 3}>
            <Wand2 className="size-4" aria-hidden />
            Ask
          </Button>
        </form>
        {configured ? (
          <div className="flex flex-wrap gap-1.5" aria-label="Examples">
            {EXAMPLES.map((ex) => (
              <button
                key={ex}
                type="button"
                onClick={() => setText(ex)}
                className="rounded-full border border-border px-2.5 py-0.5 text-xs text-muted transition-colors hover:bg-surface-2 hover:text-text"
              >
                {ex}
              </button>
            ))}
          </div>
        ) : null}

        {result ? (
          <div className="space-y-2 rounded-md bg-surface-2 px-3 py-2.5 text-sm" role="status">
            <p>
              <span className="text-muted">Understood: </span>
              {result.summary}
            </p>
            {result.intent === "change" ? (
              <p className="text-muted">The proposal is below. Nothing changes until you approve it.</p>
            ) : null}
            {result.notes?.map((n, i) => (
              <p key={i} className="flex gap-2 text-muted">
                <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                {n}
              </p>
            ))}
            {result.what_if ? <WhatIfResult result={result.what_if} tz={tz} /> : null}
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}
