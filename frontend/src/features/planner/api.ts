"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type S } from "@/lib/api/client";
import { invalidatePlanning } from "@/lib/api/invalidate";

export type Proposal = S["ProposalOut"];
export type ProposalItem = S["ProposalItemOut"];

export function useProposals() {
  return useQuery({
    queryKey: ["proposals"],
    queryFn: () => unwrap(api.GET("/api/v1/planner/proposals", { params: { query: { limit: 10 } } })),
  });
}

export function useProposal(id: string | null | undefined) {
  return useQuery({
    queryKey: ["proposal", id],
    enabled: !!id,
    queryFn: () =>
      unwrap(api.GET("/api/v1/planner/proposals/{proposal_id}", { params: { path: { proposal_id: id! } } })),
  });
}

export function usePlannerMutations() {
  const qc = useQueryClient();
  const path = (id: string) => ({ params: { path: { proposal_id: id } } });
  const store = (p: Proposal) => {
    qc.setQueryData(["proposal", p.id], p);
    return Promise.all(["proposals", "dashboard"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
  };
  return {
    propose: useMutation({
      mutationFn: (body: S["PlanRequest"]) => unwrap(api.POST("/api/v1/planner/proposals", { body })),
      onSuccess: store,
    }),
    setAccepted: useMutation({
      mutationFn: ({ id, accepted }: { id: string; accepted: Record<string, boolean> }) =>
        unwrap(api.PATCH("/api/v1/planner/proposals/{proposal_id}/items", { ...path(id), body: { accepted } })),
      onSuccess: store,
    }),
    approve: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/planner/proposals/{proposal_id}/approve", path(id))),
      onSuccess: async (p) => {
        await store(p);
        await invalidatePlanning(qc);
      },
    }),
    /** Run the background re-planning check now (it also runs on a schedule). */
    replan: useMutation({
      mutationFn: () => unwrap(api.POST("/api/v1/planner/replan")),
      onSuccess: () => Promise.all(["proposals", "dashboard"].map((k) => qc.invalidateQueries({ queryKey: [k] }))),
    }),
    reject: useMutation({
      mutationFn: (id: string) => unwrap(api.POST("/api/v1/planner/proposals/{proposal_id}/reject", path(id))),
      onSuccess: store,
    }),
  };
}

export type WhatIfRequest = S["WhatIfRequest-Input"];
export type WhatIf = S["WhatIfOut"];
export type Outlook = S["Outlook"];
export type CommandResult = S["CommandOut"];

/** Simulate a hypothetical. Read-only on the server, so nothing to invalidate. */
export function useWhatIf() {
  return useMutation({
    mutationFn: (body: WhatIfRequest) => unwrap(api.POST("/api/v1/planner/what-if", { body })),
  });
}

/** Natural-language command → a pending proposal (refetched here) or a what-if result. */
export function useCommand() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (text: string) => unwrap(api.POST("/api/v1/goalpilot/commands", { body: { text } })),
    onSuccess: async (out) => {
      if (out.proposal_id) {
        await qc.invalidateQueries({ queryKey: ["proposal", out.proposal_id] });
        await qc.invalidateQueries({ queryKey: ["proposals"] });
      }
    },
  });
}
