import { describe, expect, it, vi } from "vitest";
import { fileName, quizText, toSrt, toVtt, transcriptText } from "@/lib/export";
import { languageName, safeNext, subtitleTime, timecode, waitLabel, wordCount } from "@/lib/format";
import { isMaking } from "@/lib/queries";
import { segmentAt, splitMatches } from "@/lib/search";
import { createRefresher } from "@/lib/server/refresher";
import { hideCitations, linkCitations, readEvents } from "@/lib/sse";
import type { Job, TokenResponse } from "@/lib/types";
import { youtubeId } from "@/lib/youtube";

const segments = [
  { position: 0, start_seconds: 0, end_seconds: 1.5, text: "Hello  there" },
  { position: 1, start_seconds: 1.5, end_seconds: 3661.25, text: "a < b & c" },
];

describe("format", () => {
  it("formats timecodes", () => {
    expect([0, 75.9, 3675].map(timecode)).toEqual(["0:00", "1:15", "1:01:15"]);
  });
  it("carries rounded milliseconds into the next second", () => {
    expect(subtitleTime(59.9996, ",")).toBe("00:01:00,000");
  });
  it("only allows same-site redirects after login", () => {
    expect(safeNext("/videos/1?tab=a")).toBe("/videos/1?tab=a");
    for (const bad of [null, "", "https://evil.test", "//evil.test", "/\\evil.test", "/\t/evil.test", "javascript:alert(1)"]) {
      expect(safeNext(bad)).toBe("/dashboard");
    }
  });
});

describe("study tools", () => {
  it("describes when a card returns", () => {
    expect([10, 90, 1440, 43200].map(waitLabel)).toEqual(["10 min", "2 hours", "1 day", "30 days"]);
  });
  it("accepts the summary lengths the API accepts", () => {
    expect(["50", " 300 ", "2000"].map(wordCount)).toEqual([50, 300, 2000]);
    expect(["", "49", "2001", "1e3", "-100", "99.5", "abc"].map(wordCount)).toEqual(Array(7).fill(null));
  });
  it("names languages and survives unknown codes", () => {
    expect(languageName("hi")).toBe("Hindi");
    expect(languageName("not a code")).toBe("not a code");
  });
  it("recognises work already in progress, with the same options only", () => {
    const job = (changes: Partial<Job>) =>
      ({ status: "running", type: "quiz", input: { transcript_id: "t", difficulty: "hard" }, ...changes }) as Job;
    expect(isMaking(job({}), "quiz", "v", "t", { difficulty: "hard" })).toBe(true);
    expect(isMaking(job({}), "quiz", "v", "t", { difficulty: "easy" })).toBe(false);
    expect(isMaking(job({}), "quiz", "v", "other", { difficulty: "hard" })).toBe(false);
    expect(isMaking(job({ status: "failed" }), "quiz", "v", "t", { difficulty: "hard" })).toBe(false);
    const video = job({ type: "video", video_id: "v", input: { summarize: true, quiz: true, study_guide: true }, quiz_id: "done" });
    expect(isMaking(video, "summary", "v", "t", {})).toBe(true);
    expect(isMaking(video, "summary", "v", "t", { target_words: 100 })).toBe(false);
    expect(isMaking(video, "quiz", "v", "t", { difficulty: "medium" })).toBe(false);
    expect(isMaking(video, "study_guide", "v", "t", {})).toBe(true);
  });
});

describe("youtubeId", () => {
  it("accepts the same links as the API", () => {
    for (const url of [
      "https://www.youtube.com/watch?v=jNQXAC9IVRw&list=x", "https://youtu.be/jNQXAC9IVRw?si=1",
      "http://m.youtube.com/shorts/jNQXAC9IVRw", " https://www.youtube.com/live/jNQXAC9IVRw ",
    ]) expect(youtubeId(url)).toBe("jNQXAC9IVRw");
  });
  it("rejects everything else", () => {
    for (const url of ["", "jNQXAC9IVRw", "https://vimeo.com/1", "https://youtube.com.evil.test/watch?v=jNQXAC9IVRw",
      "https://www.youtube.com/playlist?list=abc", "ftp://youtu.be/jNQXAC9IVRw"]) expect(youtubeId(url)).toBeNull();
  });
});

describe("export", () => {
  it("writes timestamped text, SRT and VTT", () => {
    expect(transcriptText({ text: "", segments })).toBe("[0:00] Hello there\n[0:01] a < b & c\n");
    expect(transcriptText({ text: "plain", segments: [] })).toBe("plain");
    expect(toSrt(segments)).toContain("2\n00:00:01,500 --> 01:01:01,250\na < b & c\n");
    expect(toVtt(segments)).toMatch(/^WEBVTT\n\n00:00:00\.000 --> 00:00:01\.500\nHello there\n/);
    expect(toVtt(segments)).toContain("a &lt; b &amp; c");
  });
  it("leaves answers out of the questions-only quiz", () => {
    expect(quizText({ questions: [{ id: "1", position: 0, prompt: "Why?", options: ["x", "y"] }] })).toBe("1. Why?\n   A) x\n   B) y\n");
  });
  it("makes safe file names and keeps other scripts", () => {
    expect(fileName('../a: "b"/c?', "x.txt")).toBe("a-bc-x.txt");
    expect(fileName("हिन्दी पाठ", "x.txt")).toBe("हिन्दी-पाठ-x.txt");
    expect(fileName("???", "x.txt")).toBe("video-x.txt");
  });
});

describe("search", () => {
  it("treats the query as plain text and ignores case", () => {
    expect(splitMatches("A.b a.B", "a.b").filter((p) => p.match).map((p) => p.text)).toEqual(["A.b", "a.B"]);
    expect(splitMatches("aXb", "a.b")).toEqual([{ text: "aXb", match: false }]);
  });
  it("finds the line being spoken", () => {
    expect([-1, 0, 1.4, 1.5, 9999].map((t) => segmentAt(segments, t))).toEqual([-1, 0, 0, 1, 1]);
    expect(segmentAt([], 5)).toBe(-1);
  });
});

describe("token refresh", () => {
  const tokens = { access_token: "new" } as TokenResponse;
  it("shares one refresh between simultaneous and slightly later requests", async () => {
    const refresher = createRefresher();
    const call = vi.fn(async () => tokens);
    const results = await Promise.all([refresher("old", call), refresher("old", call)]);
    results.push(await refresher("old", call));
    expect(call).toHaveBeenCalledTimes(1);
    expect(results).toEqual([tokens, tokens, tokens]);
  });
  it("retries after a backend failure", async () => {
    const refresher = createRefresher();
    await expect(refresher("old", async () => { throw new Error("down"); })).rejects.toThrow("down");
    await expect(refresher("old", async () => tokens)).resolves.toBe(tokens);
  });
});

describe("chat stream", () => {
  it("reads events split anywhere, even inside a character", async () => {
    const bytes = new TextEncoder().encode('event: token\ndata: {"text":"हाँ\\n\\nyes"}\n\nevent: done\ndata: {"ok":1}\n\n');
    const body = new ReadableStream<Uint8Array>({
      start(c) { for (const b of bytes) c.enqueue(new Uint8Array([b])); c.close(); },
    });
    const events = [];
    for await (const e of readEvents(body)) events.push(e);
    expect(events).toEqual([{ event: "token", data: { text: "हाँ\n\nyes" } }, { event: "done", data: { ok: 1 } }]);
  });
  it("links known citations and drops the rest", () => {
    expect(linkCitations("A [1][2]. B [9].", [1, 2])).toBe("A [1](#cite-1) [2](#cite-2). B.");
    expect(hideCitations("A [1][2].")).toBe("A.");
  });
});
