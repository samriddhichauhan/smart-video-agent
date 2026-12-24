"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, Info, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { ErrorState, InlineError } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { PanelSkeleton } from "@/components/workspace/generate";
import { api } from "@/lib/api";
import type { ChatMessage, ChatSession } from "@/lib/types";
import { cn } from "@/lib/utils";

/**
 * The backend stores chat messages but doesn't answer them yet, so this says so rather
 * than inventing replies. Assistant messages render as soon as the API returns them.
 */
export function ChatPanel({ videoId }: { videoId: string }) {
  const client = useQueryClient();
  const [draft, setDraft] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const sessions = useQuery({ queryKey: ["chat-sessions"], queryFn: () => api.all<ChatSession>("/chat/sessions") });
  const current = sessions.data?.find((s) => s.video_id === videoId);
  const messages = useQuery({
    queryKey: ["chat-messages", current?.id],
    queryFn: () => api.get<ChatMessage[]>(`/chat/sessions/${current!.id}/messages?limit=500`),
    enabled: !!current,
  });

  const send = useMutation({
    mutationFn: async (content: string) => {
      const chat = current ?? (await api.post<ChatSession>("/chat/sessions", { video_id: videoId }));
      if (!current) client.setQueryData<ChatSession[]>(["chat-sessions"], (old = []) => [chat, ...old]);
      const message = await api.post<ChatMessage>(`/chat/sessions/${chat.id}/messages`, { content });
      return { chat, message };
    },
    onSuccess: ({ chat, message }) => {
      setDraft("");
      client.setQueryData<ChatMessage[]>(["chat-messages", chat.id], (old = []) => [...old, message]);
      client.invalidateQueries({ queryKey: ["chat-messages", chat.id] });
    },
  });
  const clear = useMutation({
    mutationFn: () => api.delete(`/chat/sessions/${current!.id}`),
    onSuccess: () => client.invalidateQueries({ queryKey: ["chat-sessions"] }),
    onError: (error) => toast.error(error.message),
  });

  const count = messages.data?.length ?? 0;
  useEffect(() => {
    const box = end.current?.parentElement;
    if (count && box) box.scrollTop = box.scrollHeight;
  }, [count]);

  const error = sessions.error ?? messages.error;
  if (error) return <ErrorState message={error.message} onRetry={() => (sessions.error ? sessions : messages).refetch()} />;
  if (sessions.isPending || (current && messages.isPending)) return <PanelSkeleton label="Loading chat" />;

  const submit = () => {
    const content = draft.trim();
    if (content && !send.isPending) send.mutate(content);
  };

  return (
    <div className="flex flex-col gap-4">
      <p className="flex gap-2.5 rounded-lg bg-muted px-3.5 py-3 text-sm">
        <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        AI answers aren’t available yet. Questions you write here are saved with this video.
      </p>
      <div className="max-h-[45dvh] min-h-40 overflow-y-auto" role="log" aria-label="Chat messages">
        {count === 0 ? (
          <p className="py-14 text-center text-sm text-muted-foreground">Write down what you want to ask about this video.</p>
        ) : (
          <ol className="space-y-3">
            {messages.data!.map((m) => (
              <li
                key={m.id}
                className={cn("w-fit max-w-[85%] rounded-2xl px-4 py-2.5 whitespace-pre-wrap break-words",
                  m.role === "user" ? "ml-auto rounded-br-md bg-primary text-primary-foreground" : "rounded-bl-md bg-muted")}
              >
                <span className="sr-only">{m.role === "user" ? "You: " : "Assistant: "}</span>{m.content}
              </li>
            ))}
          </ol>
        )}
        <div ref={end} />
      </div>
      {send.error && <InlineError>{send.error.message}</InlineError>}
      <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <Textarea
          aria-label="Your question" placeholder="Ask about this video" rows={2} maxLength={4000} className="max-h-40 resize-none"
          value={draft} onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); }
          }}
        />
        <Button type="submit" size="icon-lg" aria-label="Save question" disabled={!draft.trim() || send.isPending}><ArrowUp /></Button>
      </form>
      {count > 0 && (
        <Button variant="ghost" size="sm" className="self-start text-muted-foreground" disabled={clear.isPending} onClick={() => clear.mutate()}>
          <Trash2 /> Clear questions
        </Button>
      )}
    </div>
  );
}
