"use client";

import { useTheme } from "next-themes";
import { useState, useSyncExternalStore } from "react";
import { toast } from "sonner";
import { signOut } from "@/components/app/app-shell";
import { ErrorState, PageHeader } from "@/components/states";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { hardNavigate, session } from "@/lib/api";
import { shortDate } from "@/lib/format";
import { useMe } from "@/lib/queries";

const THEMES = [["light", "Light"], ["dark", "Dark"], ["system", "Match device"]] as const;

function Section({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-5 border-t py-8 md:grid-cols-[1fr_2fr] md:gap-12">
      <div>
        <h2 className="font-semibold">{title}</h2>
        <p className="mt-1 text-sm text-muted-foreground text-pretty">{description}</p>
      </div>
      <div>{children}</div>
    </section>
  );
}

function ThemePicker() {
  const { theme, setTheme } = useTheme();
  // The stored theme is only known in the browser.
  const mounted = useSyncExternalStore(() => () => {}, () => true, () => false);
  return (
    <fieldset className="flex flex-wrap gap-2">
      <legend className="sr-only">Theme</legend>
      {THEMES.map(([value, label]) => (
        <label key={value} className="flex h-10 cursor-pointer items-center gap-2.5 rounded-lg border bg-card px-4 text-sm font-medium has-checked:border-primary has-focus-visible:ring-3 has-focus-visible:ring-ring/50">
          <input type="radio" name="theme" value={value} checked={mounted && theme === value} onChange={() => setTheme(value)} className="accent-primary outline-none" />
          {label}
        </label>
      ))}
    </fieldset>
  );
}

export function SettingsView() {
  const me = useMe();
  const [busy, setBusy] = useState(false);

  async function signOutEverywhere() {
    setBusy(true);
    try {
      await session.logout(true);
      hardNavigate("/login");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Couldn't log out other devices.");
      setBusy(false);
    }
  }

  return (
    <div className="max-w-4xl">
      <PageHeader title="Profile and settings" />
      <Section title="Profile" description="The details on your account.">
        {me.isPending ? (
          <div className="space-y-3" role="status" aria-label="Loading profile"><Skeleton className="h-5 w-48" /><Skeleton className="h-5 w-64" /></div>
        ) : me.isError ? (
          <ErrorState message={me.error.message} onRetry={() => me.refetch()} />
        ) : (
          <dl className="grid grid-cols-[8rem_1fr] gap-y-3 text-sm">
            <dt className="text-muted-foreground">Name</dt><dd>{me.data.display_name ?? "Not set"}</dd>
            <dt className="text-muted-foreground">Email</dt><dd className="break-all">{me.data.email}</dd>
            <dt className="text-muted-foreground">Member since</dt><dd>{shortDate(me.data.created_at)}</dd>
          </dl>
        )}
      </Section>
      <Section title="Appearance" description="Saved in this browser."><ThemePicker /></Section>
      <Section title="Sessions" description="Log out here, or on every device if you think someone else has access.">
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={signOut}>Log out</Button>
          <AlertDialog>
            <AlertDialogTrigger render={<Button variant="destructive" />}>Log out everywhere</AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Log out on every device?</AlertDialogTitle>
                <AlertDialogDescription>You’ll need to log in again on each one, including this one.</AlertDialogDescription>
              </AlertDialogHeader>
              <AlertDialogFooter>
                <AlertDialogCancel>Cancel</AlertDialogCancel>
                <AlertDialogAction variant="destructive" disabled={busy} onClick={signOutEverywhere}>Log out everywhere</AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        </div>
      </Section>
    </div>
  );
}
