"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, Play, Square, Trash2, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import { toast } from "sonner";
import { ErrorState, InlineError } from "@/components/states";
import {
  AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { PanelSkeleton } from "@/components/workspace/generate";
import { PROSE } from "@/components/workspace/prose";
import { api, ApiError, askVideo } from "@/lib/api";
import { timecode } from "@/lib/format";
import { hideCitations, linkCitations } from "@/lib/sse";
import type { ChatMessage, ChatSession, Citation } from "@/lib/types";

const STARTERS = ["What is this video about?", "What are the key points?"];

type Seek = (seconds: number) => void;

function CitationButton({ citation, onSeek }: { citation: Citation; onSeek: Seek }) {
  const { start_seconds: start, quote } = citation;
  if (start === null) return null;
  return (
    <button
      type="button"
      title={`“${quote}”`}
      aria-label={`Play from ${timecode(start)}: ${quote}`}
      onClick={() => onSeek(start)}
      className="mx-0.5 inline-flex items-center gap-1 rounded-md bg-highlight px-1.5 py-0.5 align-baseline font-mono text-xs leading-none text-highlight-foreground outline-none hover:brightness-95 focus-visible:ring-3 focus-visible:ring-ring/60"
    >
      <Play className="size-2.5 fill-current" aria-hidden="true" />
      {timecode(start)}
    </button>
  );
}

function AnswerText({ content, citations = [], onSeek }: { content: string; citations?: Citation[]; onSeek: Seek }) {
  return (
    <div className={PROSE}>
      <Markdown
        disallowedElements={["img"]}
        components={{
          a: ({ href, children }) => {
            const citation = citations.find((c) => href === `#cite-${c.n}`);
            // The only links are our own citations. Anything else is plain text.
            return citation ? <CitationButton citation={citation} onSeek={onSeek} /> : <>{children}</>;
          },
        }}
      >
        {linkCitations(content, citations.map((c) => c.n))}
      </Markdown>
    </div>
  );
}

function Message({ message, onSeek }: { message: ChatMessage; onSeek: Seek }) {
  if (message.role === "user") return <Question>{message.content}</Question>;
  return (
    <li>
      <span className="sr-only">Assistant: </span>
      {message.grounding === "not_found" ? (
        <p className="text-muted-foreground">{message.content}</p>
      ) : (
        <AnswerText content={message.content} citations={message.citations ?? []} onSeek={onSeek} />
      )}
      {message.grounding === "unverified" && (
        <p className="mt-2 flex items-start gap-2 text-sm text-muted-foreground">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          Some of this couldn’t be matched to the transcript. Check it against the video.
        </p>
      )}
    </li>
  );
}

function Question({ children }: { children: string }) {
  return (
    <li className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-secondary px-4 py-2.5 break-words whitespace-pre-wrap">
      <span className="sr-only">You: </span>{children}
    </li>
  );
}

export function ChatPanel({ videoId, transcriptId, onSeek }: { videoId: string; transcriptId?: string; onSeek: Seek }) {
  const client = useQueryClient();
  const [draft, setDraft] = useState("");
  const [partial, setPartial] = useState("");
  const log = useRef<HTMLDivElement>(null);
  const abort = useRef<AbortController | null>(null);
  const sessions = useQuery({ queryKey: ["chat-sessions"], queryFn: () => api.all<ChatSession>("/chat/sessions") });
  const current = sessions.data?.find((s) => s.video_id === videoId);
  const messages = useQuery({
    queryKey: ["chat-messages", current?.id],
    queryFn: () => api.get<ChatMessage[]>(`/chat/sessions/${current!.id}/messages?limit=500`),
    enabled: !!current,
  });

  const ask = useMutation({
    mutationFn: async (question: string) => {
      abort.current = new AbortController();
      let chat = current;
      if (!chat) {
        const created = await api.post<ChatSession>("/chat/sessions", { video_id: videoId });
        client.setQueryData<ChatMessage[]>(["chat-messages", created.id], []);
        client.setQueryData<ChatSession[]>(["chat-sessions"], (old = []) => [created, ...old]);
        chat = created;
      }
      const exchange = await askVideo(chat.id, { question, transcript_id: transcriptId }, setPartial, abort.current.signal);
      return { chatId: chat.id, exchange };
    },
    onMutate: () => { setDraft(""); setPartial(""); },
    onSuccess: ({ chatId, exchange }) =>
      client.setQueryData<ChatMessage[]>(["chat-messages", chatId], (old = []) => [...old, exchange.question, exchange.answer]),
    // Nothing was stored, so give the question back, unless another is already being typed.
    onError: (_, question) => setDraft((now) => now || question),
  });
  const clear = useMutation({
    mutationFn: () => api.delete(`/chat/sessions/${current!.id}`),
    onSuccess: () => {
      ask.reset();
      return client.invalidateQueries({ queryKey: ["chat-sessions"] });
    },
    onError: (error) => toast.error(error.message),
  });

  useEffect(() => () => abort.current?.abort(), []);

  const count = messages.data?.length ?? 0;
  useEffect(() => {
    const box = log.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, [count, ask.isPending]);
  useEffect(() => {
    // Follow the answer, unless the reader has scrolled up.
    const box = log.current;
    if (partial && box && box.scrollHeight - box.scrollTop - box.clientHeight < 120) box.scrollTop = box.scrollHeight;
  }, [partial]);

  const error = sessions.error ?? messages.error;
  if (error) return <ErrorState message={error.message} onRetry={() => (sessions.error ? sessions : messages).refetch()} />;
  if (sessions.isPending || (current && messages.isPending)) return <PanelSkeleton label="Loading chat" />;

  const send = (text: string) => {
    if (text.trim() && !ask.isPending && transcriptId) ask.mutate(text.trim());
  };
  const stopped = ask.error instanceof ApiError && ask.error.code === "stopped";

  return (
    <div className="flex flex-col gap-4">
      <div ref={log} tabIndex={0} className="max-h-[50dvh] min-h-40 overflow-y-auto rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring/50 lg:max-h-[calc(100dvh-20rem)]" role="log" aria-label="Chat messages">
        {count === 0 && !ask.isPending ? (
          <div className="py-10 text-center">
            <h2 className="text-base font-semibold">Ask about this video</h2>
            <p className="mx-auto mt-1 max-w-xs text-sm text-muted-foreground text-pretty">Answers come only from the transcript, with links to the moment they’re from.</p>
            <div className="mt-5 flex flex-wrap justify-center gap-2">
              {STARTERS.map((q) => <Button key={q} variant="outline" size="sm" disabled={!transcriptId} onClick={() => send(q)}>{q}</Button>)}
            </div>
          </div>
        ) : (
          <ol className="space-y-6 pr-2">
            {messages.data?.map((m) => <Message key={m.id} message={m} onSeek={onSeek} />)}
            {ask.isPending && (
              <>
                <Question>{ask.variables}</Question>
                {/* Hidden from screen readers until finished, so they don't hear every fragment. */}
                <li aria-hidden={partial ? true : undefined}>
                  {partial ? <AnswerText content={hideCitations(partial)} onSeek={onSeek} /> : <p className="animate-pulse text-muted-foreground">Searching the transcript…</p>}
                </li>
              </>
            )}
          </ol>
        )}
      </div>

      {ask.error && !stopped && <InlineError>{ask.error.message}</InlineError>}
      <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); send(draft); }}>
        <Textarea
          aria-label="Your question" placeholder={count ? "Ask a follow-up" : "Ask about this video"} rows={2} maxLength={2000} className="max-h-40 resize-none"
          value={draft} onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(draft); }
          }}
        />
        {ask.isPending ? (
          <Button type="button" variant="outline" size="icon-lg" aria-label="Stop answering" onClick={() => abort.current?.abort()}><Square className="fill-current" /></Button>
        ) : (
          <Button type="submit" size="icon-lg" aria-label="Ask" disabled={!draft.trim() || !transcriptId}><ArrowUp /></Button>
        )}
      </form>
      {count > 0 && (
        <AlertDialog>
          <AlertDialogTrigger render={<Button variant="ghost" size="sm" className="self-start text-muted-foreground" disabled={ask.isPending || clear.isPending} />}>
            <Trash2 /> Clear chat
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Clear this chat?</AlertDialogTitle>
              <AlertDialogDescription>Every question and answer about this video will be deleted. You can’t undo this.</AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              <AlertDialogCancel variant="destructive" onClick={() => clear.mutate()}>Clear chat</AlertDialogCancel>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      )}
    </div>
  );
}
