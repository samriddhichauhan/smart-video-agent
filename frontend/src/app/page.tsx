import { ArrowRight } from "lucide-react";
import { cookies } from "next/headers";
import Link from "next/link";
import { Brand } from "@/components/brand";
import { ThemeToggle } from "@/components/theme-toggle";
import { buttonVariants, Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { REFRESH_COOKIE } from "@/lib/cookies";
import { timecode } from "@/lib/format";

// Real output: YouTube's first video, run through this app's transcriber.
const SAMPLE = [
  { at: 0, text: "Alright, so here we are, one of the elephants." },
  { at: 4, text: "The cool thing about these guys is that they have really, really, really long trunks." },
  { at: 12, text: "And that's cool." },
  { at: 16, text: "And that's pretty much all there is to say." },
];

const FEATURES = [
  {
    title: "Find the exact moment",
    body: "Search every word that was said. Pick a line and the video jumps there, and the transcript follows along as it plays.",
  },
  {
    title: "Get the point first",
    body: "Read a structured summary with key points and concepts, then decide which parts deserve a full watch.",
  },
  {
    title: "Check what stuck",
    body: "Take a multiple-choice quiz written from the transcript. See what you missed, and try again later.",
  },
  {
    title: "Study in English",
    body: "Translate speech from Hindi and other languages into an English transcript with the same timestamps.",
  },
  {
    title: "Take it with you",
    body: "Export transcripts as text or subtitles, summaries as Markdown, and quizzes ready to print.",
  },
];

export default async function LandingPage() {
  const signedIn = (await cookies()).has(REFRESH_COOKIE);
  return (
    <div className="mx-auto max-w-6xl px-5 sm:px-8">
      <header className="flex h-20 items-center justify-between gap-3">
        <Brand />
        <nav aria-label="Account" className="flex items-center gap-1 sm:gap-2">
          <ThemeToggle />
          {signedIn ? (
            <Link href="/dashboard" className={buttonVariants()}>Dashboard</Link>
          ) : (
            <>
              <Link href="/login" className={buttonVariants({ variant: "ghost" })}>Log in</Link>
              <Link href="/register" className={buttonVariants({ className: "max-sm:hidden" })}>Create account</Link>
            </>
          )}
        </nav>
      </header>

      <main>
        <section className="grid items-center gap-12 pt-12 pb-20 lg:grid-cols-[1.1fr_1fr] lg:gap-16 lg:pt-20 lg:pb-28">
          <div>
            <h1 className="text-4xl leading-[1.05] font-semibold sm:text-6xl">Study the video, not the scrub bar</h1>
            <p className="mt-6 max-w-lg text-lg text-muted-foreground text-pretty">
              Paste a YouTube link. Get a transcript you can search, a summary you can skim and a quiz that shows what you remember.
            </p>
            <form action="/submit" className="mt-8 flex max-w-lg flex-col gap-2 sm:flex-row">
              <label htmlFor="hero-url" className="sr-only">YouTube link</label>
              <Input id="hero-url" name="url" type="url" required placeholder="https://www.youtube.com/watch?v=…" className="h-11 bg-card" />
              <Button type="submit" size="lg">Start studying <ArrowRight /></Button>
            </form>
          </div>

          <figure>
            <ol className="rounded-xl border bg-card p-3 sm:p-4">
              {SAMPLE.map((line) => (
                <li key={line.at} className="flex gap-4 rounded-lg px-3 py-3">
                  <span className="pt-0.5 font-mono text-sm text-muted-foreground">{timecode(line.at)}</span>
                  <p className="text-pretty">
                    {line.at === 4 ? (
                      <>
                        The cool thing about these guys is that they have{" "}
                        <mark className="rounded-sm bg-highlight box-decoration-clone px-0.5 text-highlight-foreground">
                          really, really, really long trunks.
                        </mark>
                      </>
                    ) : line.text}
                  </p>
                </li>
              ))}
            </ol>
            <figcaption className="mt-3 px-1 text-sm text-muted-foreground">
              Unedited transcript of{" "}
              <a className="underline underline-offset-4" href="https://www.youtube.com/watch?v=jNQXAC9IVRw">Me at the zoo</a>, the first video on YouTube.
            </figcaption>
          </figure>
        </section>

        <section aria-labelledby="features" className="border-t py-16 lg:grid lg:grid-cols-[1fr_2fr] lg:gap-16 lg:py-24">
          <h2 id="features" className="max-w-xs text-3xl font-semibold">Everything beside the player</h2>
          <dl className="mt-10 divide-y lg:mt-0">
            {FEATURES.map((f) => (
              <div key={f.title} className="grid gap-1 py-6 first:pt-0 last:pb-0 sm:grid-cols-[14rem_1fr] sm:gap-8">
                <dt className="font-semibold">{f.title}</dt>
                <dd className="text-muted-foreground text-pretty">{f.body}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section className="flex flex-col items-start gap-6 border-t py-16 sm:flex-row sm:items-center sm:justify-between">
          <h2 className="max-w-md text-2xl font-semibold sm:text-3xl">Start with a lecture you’ve been putting off</h2>
          <Link href={signedIn ? "/submit" : "/register"} className={buttonVariants({ size: "lg" })}>
            {signedIn ? "Add a video" : "Create account"}
          </Link>
        </section>
      </main>
    </div>
  );
}
