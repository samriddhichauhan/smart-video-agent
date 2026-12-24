"use client";

import { Bookmark, Clapperboard, Search } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { VideoCard, videoGrid, VideoGridSkeleton } from "@/components/app/video-card";
import { EmptyState, ErrorState, PageHeader } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useSaved, useVideos } from "@/lib/queries";
import type { Video } from "@/lib/types";

export function Library() {
  const [search, setSearch] = useState("");
  const videos = useVideos();
  const saved = useSaved();

  const grid = (query: { isPending: boolean; error: Error | null; refetch: () => unknown }, items: Video[] | undefined, empty: React.ReactNode) => {
    if (query.isPending) return <VideoGridSkeleton count={6} />;
    if (query.error) return <ErrorState message={query.error.message} onRetry={() => query.refetch()} />;
    if (!items?.length) return empty;
    const needle = search.trim().toLowerCase();
    const matches = items.filter((v) => `${v.title ?? ""} ${v.channel ?? ""}`.toLowerCase().includes(needle));
    if (!matches.length) {
      return <EmptyState icon={Search} title="No matches" description={`Nothing here has “${search.trim()}” in its title or channel.`} />;
    }
    return <div className={videoGrid}>{matches.map((v) => <VideoCard key={v.id} video={v} canDelete />)}</div>;
  };

  return (
    <>
      <PageHeader title="Library" description="Every video you’ve processed, and the ones you saved.">
        <Link href="/submit" className={buttonVariants()}>Add video</Link>
      </PageHeader>
      <Tabs defaultValue="saved" className="gap-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <TabsList>
            <TabsTrigger value="saved">Saved</TabsTrigger>
            <TabsTrigger value="all">All videos</TabsTrigger>
          </TabsList>
          <div className="relative sm:w-72">
            <Search className="pointer-events-none absolute top-3 left-3 size-4 text-muted-foreground" aria-hidden="true" />
            <Input type="search" aria-label="Search your library" placeholder="Search title or channel" className="pl-9" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
        </div>
        <TabsContent value="saved">
          {grid(saved, saved.data?.map((s) => s.video), (
            <EmptyState icon={Bookmark} title="Nothing saved yet" description="Use the bookmark on any video to keep it here." />
          ))}
        </TabsContent>
        <TabsContent value="all">
          {grid(videos, videos.data, (
            <EmptyState icon={Clapperboard} title="No videos yet" description="Add a YouTube link to build your library.">
              <Link href="/submit" className={buttonVariants()}>Add your first video</Link>
            </EmptyState>
          ))}
        </TabsContent>
      </Tabs>
    </>
  );
}
