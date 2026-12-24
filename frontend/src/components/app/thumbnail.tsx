import Image from "next/image";
import { timecode } from "@/lib/format";
import { cn } from "@/lib/utils";
import { thumbnail } from "@/lib/youtube";

export function Thumbnail({ youtubeId, duration, className }: {
  youtubeId: string; duration?: number | null; className?: string;
}) {
  return (
    <div className={cn("relative aspect-video overflow-hidden rounded-lg bg-muted", className)}>
      <Image src={thumbnail(youtubeId)} alt="" fill sizes="(min-width: 1024px) 20rem, 50vw" className="object-cover" unoptimized />
      {duration != null && (
        <span className="absolute right-1.5 bottom-1.5 rounded bg-black/80 px-1.5 py-0.5 font-mono text-xs text-white">
          {timecode(duration)}
        </span>
      )}
    </div>
  );
}
