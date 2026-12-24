"use client";

import { useEffect, useEffectEvent, useImperativeHandle, useRef, useState } from "react";

interface YTPlayer {
  seekTo(seconds: number, allowSeekAhead: boolean): void;
  playVideo(): void;
  getCurrentTime(): number;
  destroy(): void;
}
interface YTApi {
  Player: new (el: HTMLElement, options: {
    host: string; videoId: string; width: string; height: string; playerVars: Record<string, string | number>;
    events: { onReady: () => void; onError: (e: { data: number }) => void };
  }) => YTPlayer;
}
declare global {
  interface Window { YT?: YTApi; onYouTubeIframeAPIReady?: () => void }
}

let loading: Promise<YTApi> | null = null;
function loadApi(): Promise<YTApi> {
  loading ??= new Promise<YTApi>((resolve, reject) => {
    if (window.YT?.Player) return resolve(window.YT);
    window.onYouTubeIframeAPIReady = () => resolve(window.YT!);
    const script = document.createElement("script");
    script.src = "https://www.youtube.com/iframe_api";
    script.onerror = () => { loading = null; script.remove(); reject(new Error("blocked")); };
    document.head.append(script);
  });
  return loading;
}

export interface PlayerHandle { seek(seconds: number): void }

export function Player({ youtubeId, title, onTime, ref }: {
  youtubeId: string; title: string; onTime: (seconds: number) => void; ref: React.Ref<PlayerHandle>;
}) {
  const host = useRef<HTMLDivElement>(null);
  const player = useRef<YTPlayer | null>(null);
  const [error, setError] = useState<string | null>(null);

  const tick = useEffectEvent(onTime);

  useImperativeHandle(ref, () => ({
    seek(seconds) {
      player.current?.seekTo(seconds, true);
      player.current?.playVideo();
    },
  }), []);

  useEffect(() => {
    let disposed = false;
    let instance: YTPlayer | undefined;
    let timer: ReturnType<typeof setInterval> | undefined;
    // The API replaces the element it's given, so hand it one React doesn't own.
    const target = document.createElement("div");
    host.current?.append(target);

    loadApi().then((YT) => {
      if (disposed) return;
      instance = new YT.Player(target, {
        host: "https://www.youtube-nocookie.com",
        videoId: youtubeId, width: "100%", height: "100%",
        playerVars: { playsinline: 1, rel: 0, origin: window.location.origin },
        events: {
          onReady: () => {
            if (disposed) return;
            player.current = instance!;
            timer = setInterval(() => tick(instance!.getCurrentTime()), 400);
          },
          onError: ({ data }) => setError(
            data === 101 || data === 150 ? "The owner doesn’t allow this video to play on other sites."
              : data === 100 ? "This video was removed or made private." : "YouTube couldn’t play this video here."),
        },
      });
    }, () => { if (!disposed) setError("The YouTube player couldn’t load. An ad blocker or your network may be blocking it."); });

    const container = host.current;
    return () => {
      disposed = true;
      clearInterval(timer);
      player.current = null;
      instance?.destroy();
      container?.replaceChildren();
    };
  }, [youtubeId]);

  return (
    <div className="relative aspect-video overflow-hidden rounded-xl bg-black" role="region" aria-label={`Video player: ${title}`}>
      <div ref={host} className="absolute inset-0 [&_iframe]:size-full" />
      {error && (
        <div role="alert" className="absolute inset-0 grid place-content-center gap-3 bg-black p-6 text-center text-sm text-white">
          <p>{error}</p>
          <a className="font-medium underline underline-offset-4" href={`https://www.youtube.com/watch?v=${youtubeId}`} target="_blank" rel="noreferrer">Watch on YouTube</a>
        </div>
      )}
    </div>
  );
}
