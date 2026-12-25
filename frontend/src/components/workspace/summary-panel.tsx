"use client";

import { NotebookText, RefreshCw } from "lucide-react";
import { useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ErrorState, InlineError } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { GeneratePrompt, GenerateStatus, PanelSkeleton } from "@/components/workspace/generate";
import { PROSE } from "@/components/workspace/prose";
import { MAX_WORDS, MIN_WORDS, wordCount } from "@/lib/format";
import { useGenerate } from "@/lib/queries";
import type { Summary } from "@/lib/types";

const PRESETS = [100, 250, 600];

/** `words` is the chosen length; null is the standard summary, which has no set length. */
export function SummaryPanel({ summary, loading, error, onRetry, videoId, transcriptId, words, onWords }: {
  summary?: Summary; loading: boolean; error: Error | null; onRetry: () => void; videoId: string; transcriptId?: string;
  words: number | null; onWords: (words: number | null) => void;
}) {
  const [typed, setTyped] = useState<string | null>(null); // null while a preset is chosen
  const custom = typed ?? (words !== null && !PRESETS.includes(words) ? String(words) : null);
  const invalid = custom !== null && wordCount(custom) === null;
  const generation = useGenerate("summary", videoId, transcriptId, words ? { target_words: words } : {});
  if (error) return <ErrorState message={error.message} onRetry={onRetry} />;

  const type = (text: string) => {
    setTyped(text);
    const n = wordCount(text);
    if (n) onWords(n);
  };
  return (
    <div>
      <div className="mb-6 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <label htmlFor="summary-length" className="text-muted-foreground">Length</label>
          <select
            id="summary-length"
            className="h-10 rounded-lg border border-input bg-card px-3 outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            value={custom !== null ? "custom" : words ?? "standard"}
            onChange={(e) => {
              const { value } = e.target;
              if (value === "custom") return type(String(words ?? 300));
              setTyped(null);
              onWords(value === "standard" ? null : Number(value));
            }}
          >
            <option value="standard">Standard</option>
            <option value="100">Short, about 100 words</option>
            <option value="250">Medium, about 250 words</option>
            <option value="600">Long, about 600 words</option>
            <option value="custom">Custom</option>
          </select>
          {custom !== null && (
            <label className="flex items-center gap-2">
              <span className="sr-only">Number of words</span>
              <Input
                type="number" inputMode="numeric" min={MIN_WORDS} max={MAX_WORDS} step={50} className="h-10 w-24 bg-card" value={custom}
                onChange={(e) => type(e.target.value)} aria-invalid={invalid} aria-describedby={invalid ? "length-error" : undefined}
              />
              <span aria-hidden="true">words</span>
            </label>
          )}
        </div>
        {invalid && <div className="mt-2"><InlineError id="length-error">{`Choose between ${MIN_WORDS} and ${MAX_WORDS.toLocaleString()} words.`}</InlineError></div>}
      </div>
      {loading ? (
        <PanelSkeleton label="Loading summary" />
      ) : !summary ? (
        <GeneratePrompt
          generation={generation} disabled={!transcriptId || invalid} icon={NotebookText} title={words ? `No ${words}-word summary yet` : "No summary yet"}
          description="Create one from the transcript, with the most important points." action="Create summary"
        />
      ) : (
        <>
          {/* No raw HTML plugin: any HTML in the model's output is shown as text. Images are dropped. */}
          <div className={PROSE}><Markdown remarkPlugins={[remarkGfm]} disallowedElements={["img"]}>{summary.content}</Markdown></div>
          <div className="mt-8 flex flex-wrap items-center gap-3 border-t pt-4">
            <Button variant="outline" size="sm" disabled={generation.busy || !transcriptId || invalid} onClick={() => generation.start(true)}><RefreshCw /> Write a new version</Button>
            <GenerateStatus generation={generation} />
          </div>
        </>
      )}
    </div>
  );
}
