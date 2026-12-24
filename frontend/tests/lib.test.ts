import { describe, expect, it, vi } from "vitest";
import { fileName, quizText, toSrt, toVtt, transcriptText } from "@/lib/export";
import { safeNext, subtitleTime, timecode } from "@/lib/format";
import { segmentAt, splitMatches } from "@/lib/search";
import { createRefresher } from "@/lib/server/refresher";
import type { TokenResponse } from "@/lib/types";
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
