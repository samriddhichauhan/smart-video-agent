"use client";

import { Bookmark, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Thumbnail } from "@/components/app/thumbnail";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { shortDate, videoTitle } from "@/lib/format";
import { useDeleteVideo, useToggleSaved } from "@/lib/queries";
import type { Video } from "@/lib/types";
import { cn } from "@/lib/utils";

export const videoGrid = "grid gap-x-5 gap-y-8 sm:grid-cols-2 xl:grid-cols-3";

export function SaveButton({ videoId, title, withLabel = false }: { videoId: string; title: string; withLabel?: boolean }) {
  const { saved, toggle, busy } = useToggleSaved(videoId);
  return (
    <Button
      variant={withLabel ? "outline" : "ghost"}
      size={withLabel ? "default" : "icon"}
      aria-pressed={saved}
      aria-label={withLabel ? undefined : `Save ${title}`}
      disabled={busy}
      onClick={toggle}
    >
      <Bookmark className={cn(saved && "fill-current")} />
      {withLabel && (saved ? "Saved" : "Save")}
    </Button>
  );
}

export function VideoCard({ video, canDelete = false }: { video: Video; canDelete?: boolean }) {
  const [confirming, setConfirming] = useState(false);
  const remove = useDeleteVideo();
  const title = videoTitle(video);
  return (
    <article className="group">
      <Link href={`/videos/${video.id}`} className="block rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring/50">
        <Thumbnail youtubeId={video.youtube_video_id} duration={video.duration_seconds} />
        <h3 className="mt-3 line-clamp-2 font-medium underline-offset-4 group-hover:underline">{title}</h3>
      </Link>
      <div className="mt-1 flex items-center gap-1">
        <p className="min-w-0 flex-1 truncate text-sm text-muted-foreground">
          {[video.channel, shortDate(video.created_at)].filter(Boolean).join(" · ")}
        </p>
        <SaveButton videoId={video.id} title={title} />
        {canDelete && (
          <Button variant="ghost" size="icon" aria-label={`Delete ${title}`} onClick={() => setConfirming(true)}>
            <Trash2 />
          </Button>
        )}
      </div>
      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete this video?</AlertDialogTitle>
            <AlertDialogDescription>
              “{title}” will be removed with its transcripts, summaries, quizzes and chat. You can’t undo this.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              disabled={remove.isPending}
              onClick={() => remove.mutate(video.id, { onSettled: () => setConfirming(false) })}
            >
              Delete video
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </article>
  );
}

export function VideoGridSkeleton({ count = 3 }: { count?: number }) {
  return (
    <div className={videoGrid} role="status" aria-label="Loading videos">
      {Array.from({ length: count }, (_, i) => (
        <div key={i}>
          <Skeleton className="aspect-video w-full" />
          <Skeleton className="mt-3 h-5 w-4/5" />
          <Skeleton className="mt-2 h-4 w-2/5" />
        </div>
      ))}
    </div>
  );
}
