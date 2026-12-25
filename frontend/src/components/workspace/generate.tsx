"use client";

import { LoaderCircle, type LucideIcon } from "lucide-react";
import { EmptyState, InlineError } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { stageLabel } from "@/lib/format";
import type { useGenerate } from "@/lib/queries";

export type Generation = ReturnType<typeof useGenerate>;
type Progress = Pick<Generation, "busy" | "stage" | "error">;

export function PanelSkeleton({ label }: { label: string }) {
  return (
    <div className="space-y-3" role="status" aria-label={label}>
      <Skeleton className="h-6 w-2/5" /><Skeleton className="h-4" /><Skeleton className="h-4 w-11/12" /><Skeleton className="h-4 w-4/5" />
    </div>
  );
}

export function GenerateStatus({ generation }: { generation: Progress }) {
  if (generation.busy) {
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
        <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />{stageLabel(generation.stage)}…
      </p>
    );
  }
  return generation.error ? <InlineError>{generation.error}</InlineError> : null;
}

export function GeneratePrompt({ generation, disabled, icon, title, description, action }: {
  generation: Generation; disabled: boolean; icon: LucideIcon; title: string; description: string; action: string;
}) {
  return (
    <EmptyState icon={icon} title={title} description={description}>
      <div className="flex flex-col items-center gap-4">
        {!generation.busy && <Button disabled={disabled} onClick={() => generation.start()}>{generation.error ? "Try again" : action}</Button>}
        <GenerateStatus generation={generation} />
      </div>
    </EmptyState>
  );
}
