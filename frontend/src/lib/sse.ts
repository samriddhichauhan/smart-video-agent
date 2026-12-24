export interface ServerEvent { event: string; data: unknown }

/** Reads server-sent events from a fetch response, however the network splits them. */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<ServerEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      let end: number;
      while ((end = buffer.indexOf("\n\n")) >= 0) {
        const lines = buffer.slice(0, end).split("\n");
        buffer = buffer.slice(end + 2);
        const field = (name: string) =>
          lines.filter((l) => l.startsWith(`${name}: `)).map((l) => l.slice(name.length + 2)).join("\n");
        const data = field("data");
        if (data) yield { event: field("event") || "message", data: JSON.parse(data) };
      }
      if (done) return;
    }
  } finally {
    // Leaving the page mid-answer closes the connection.
    await reader.cancel().catch(() => undefined);
  }
}

/** Citations as Markdown links the chat can turn into buttons: "[2]" → "[2](#cite-2)". */
export function linkCitations(text: string, known: number[]): string {
  return text.replace(/ ?\[(\d+)\](?!\()/g, (_, n) => (known.includes(Number(n)) ? ` [${n}](#cite-${n})` : ""));
}

/** While text is still arriving there are no timestamps yet, so hide the bare numbers. */
export const hideCitations = (text: string) => text.replace(/ ?\[\d+\]/g, "");
