import { readFile } from "node:fs/promises";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const PASSWORD = "a-long-passw0rd";
const VIDEO = "https://youtu.be/jNQXAC9IVRw";
let n = 0;

async function register(page: Page, next = "") {
  const email = `user-${process.pid}-${Date.now()}-${n++}@example.com`;
  await page.goto(`/register${next}`);
  await page.getByLabel("Name (optional)").fill("Sam");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await page.waitForURL(next ? /\/submit/ : /\/dashboard/);
  return email;
}

/** Runs a video through the real job queue and opens its workspace. */
async function study(page: Page, { summary = true, quiz = true } = {}) {
  await page.goto("/submit");
  await page.getByLabel("YouTube link").fill(VIDEO);
  if (!summary) await page.getByRole("checkbox", { name: "AI summary" }).click();
  if (!quiz) await page.getByRole("checkbox", { name: "Multiple-choice quiz" }).click();
  await page.getByRole("button", { name: "Process video" }).click();
  await expect(page.getByRole("heading", { name: "Your video is ready" })).toBeVisible({ timeout: 25_000 });
  await page.getByRole("link", { name: "Open study page" }).click();
  await expect(page.getByRole("heading", { name: "Me at the zoo" })).toBeVisible();
}

async function createNotes(page: Page) {
  await page.getByRole("tab", { name: "Notes" }).click();
  await page.getByRole("button", { name: "Create study notes" }).click();
  await expect(page.getByRole("heading", { name: "Key takeaways" })).toBeVisible();
}

const nav = (page: Page) => page.getByRole("navigation", { name: "Main" }).filter({ visible: true });

test("landing link survives registration and becomes a processed video @mobile", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("YouTube link").fill(VIDEO);
  await page.getByRole("button", { name: "Start studying" }).click();
  await expect(page).toHaveURL(/\/login\?next=/);
  const next = new URL(page.url()).search;
  await register(page, next);
  await expect(page.getByLabel("YouTube link")).toHaveValue(VIDEO);

  await page.getByRole("button", { name: "Process video" }).click();
  await expect(page.getByRole("heading", { name: "Processing your video" })).toBeVisible();
  await page.reload(); // progress lives in the URL
  await expect(page.getByRole("heading", { name: "Your video is ready" })).toBeVisible({ timeout: 25_000 });
  await page.getByRole("link", { name: "Open study page" }).click();
  await expect(page.getByRole("heading", { name: "Me at the zoo" })).toBeVisible();
  await expect(page.getByText("they have really long trunks")).toBeVisible();
});

test("login, wrong password, log out and route protection", async ({ page }) => {
  const email = await register(page);
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/library");
  await expect(page).toHaveURL(/\/login\?next=%2Flibrary/);

  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("wrong-passw0rd");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByText("Invalid email or password.")).toBeVisible();
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page).toHaveURL(/\/library$/);
});

test("registration explains weak passwords and taken emails", async ({ page, browser }) => {
  const email = await register(page);
  const other = await (await browser.newContext()).newPage();
  await other.goto("/register");
  await other.getByLabel("Email").fill(email);
  await other.getByLabel("Password").fill("short");
  await other.getByRole("button", { name: "Create account" }).click();
  await expect(other.getByRole("alert").filter({ hasText: "Use at least 10 characters" })).toBeVisible();
  await other.getByLabel("Password").fill(PASSWORD);
  await other.getByRole("button", { name: "Create account" }).click();
  await expect(other.getByText("An account with this email already exists.")).toBeVisible();
  await other.context().close();
});

test("expired access tokens refresh without ending the session", async ({ page, context }) => {
  await register(page);
  for (let i = 0; i < 3; i++) {
    await context.clearCookies({ name: "ava_access" });
    await page.reload(); // several requests at once, all holding the same single-use token
    await expect(page.getByRole("heading", { name: "No videos yet" })).toBeVisible();
  }
  const cookies = await context.cookies();
  expect(cookies.filter((c) => c.name.startsWith("ava_")).map((c) => c.httpOnly)).toEqual([true, true]);

  await context.addCookies([{ name: "ava_refresh", value: "x".repeat(43), url: "http://localhost:3100" }]);
  await context.clearCookies({ name: "ava_access" });
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login\?next=%2Fdashboard/);
});

test("the proxy hides token endpoints and rejects other origins", async ({ page }) => {
  await register(page);
  const headers = { origin: "http://localhost:3100" };
  expect((await page.request.post("/api/v1/auth/refresh", { data: {}, headers })).status()).toBe(404);
  const evil = { origin: "https://evil.test" };
  expect((await page.request.post("/api/v1/videos", { data: { url: VIDEO }, headers: evil })).status()).toBe(403);
  expect((await page.request.post("/api/session/logout", { data: {}, headers: evil })).status()).toBe(403);
});

test("workspace: transcript search, summary and export @mobile", async ({ page }) => {
  await register(page);
  await study(page);

  const player = page.getByRole("region", { name: "Video player: Me at the zoo" });
  const [frame, box] = [await player.locator("iframe").boundingBox(), await player.boundingBox()];
  expect([frame!.width, frame!.height].map(Math.round)).toEqual([box!.width, box!.height].map(Math.round));

  await page.getByLabel("Search transcript").fill("TRUNKS");
  await expect(page.getByText("1 matching line")).toBeVisible();
  await expect(page.locator("mark")).toHaveText("trunks");
  await page.getByLabel("Search transcript").fill("giraffe");
  await expect(page.getByText("Nobody says “giraffe” in this video.")).toBeVisible();
  await page.getByLabel("Search transcript").fill("");
  await page.getByRole("button", { name: /Play from 0:12/ }).click();
  await expect(page.getByRole("button", { name: /Play from 0:12/ })).toHaveAttribute("aria-current", "true");

  await page.getByRole("tab", { name: "Summary" }).click();
  await expect(page.getByRole("heading", { name: "Executive Summary" })).toBeVisible();
  expect(await page.evaluate(() => "__xss" in window)).toBe(false);

  await page.getByRole("button", { name: "Export" }).click();
  const waiting = page.waitForEvent("download");
  await page.getByRole("menuitem", { name: "Subtitles (.srt)", exact: true }).click();
  const file = await waiting;
  expect(file.suggestedFilename()).toBe("Me-at-the-zoo-subtitles.srt");
  expect(await readFile(await file.path(), "utf8")).toContain("00:00:04,000 --> 00:00:08,000\nThe cool thing");
});

test("chat: streamed answer, timestamp jump, follow-up, not found, history @mobile", async ({ page }) => {
  await register(page);
  await study(page, { summary: false, quiz: false });
  await page.getByRole("tab", { name: "Chat" }).click();
  const log = page.getByRole("log");
  const ask = async (question: string) => {
    await page.getByLabel("Your question").fill(question);
    await page.getByRole("button", { name: "Ask", exact: true }).click();
  };

  await ask("What do these guys have, slowly?");
  await expect(log).toContainText("These guys");
  await expect(page.getByRole("button", { name: "Stop answering" })).toBeVisible(); // text shows before it's done
  await expect(log.locator("strong")).toHaveText("really long trunks");
  const jump = log.getByRole("button", { name: /Play from 0:04: The cool thing/ }).first();
  await expect(jump).toBeVisible();
  await expect(log).not.toContainText("[1]");
  await jump.click();
  await page.getByRole("tab", { name: "Transcript" }).click();
  await expect(page.getByRole("button", { name: /Play from 0:04/ })).toHaveAttribute("aria-current", "true");
  await page.getByRole("tab", { name: "Chat" }).click();

  await ask("Tell me more");
  await expect(log).toContainText("Follow-up after 2 earlier messages");
  await ask("What is the capital of France, these guys?");
  await expect(log).toContainText("I couldn’t find an answer to that in this video.");
  await ask("Say something wrong about elephants");
  await expect(log).toContainText("couldn’t be matched to the transcript");

  await ask("Is there a limit on elephants?");
  await expect(page.getByRole("alert").filter({ hasText: "request limit" })).toBeVisible();
  await expect(page.getByLabel("Your question")).toHaveValue("Is there a limit on elephants?");

  await page.reload();
  await page.getByRole("tab", { name: "Chat" }).click();
  await expect(log.getByRole("listitem")).toHaveCount(8);
  await expect(jump).toBeVisible();
  await page.getByRole("button", { name: "Clear chat" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Clear chat" }).click();
  await expect(page.getByRole("heading", { name: "Ask about this video" })).toBeVisible();
});

test("chat: stopping an answer gives the question back", async ({ page }) => {
  await register(page);
  await study(page, { summary: false, quiz: false });
  await page.getByRole("tab", { name: "Chat" }).click();
  await page.getByLabel("Your question").fill("What do these guys have, slowly?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("log")).toContainText("These guys");
  await page.getByRole("button", { name: "Stop answering" }).click();
  await expect(page.getByLabel("Your question")).toHaveValue("What do these guys have, slowly?");
  await expect(page.getByRole("tabpanel", { name: "Chat" }).getByRole("alert")).toHaveCount(0);
});

test("summary and quiz can be created later, and the quiz is scored", async ({ page }) => {
  await register(page);
  await study(page, { summary: false, quiz: false });

  await page.getByRole("tab", { name: "Summary" }).click();
  await page.getByRole("button", { name: "Create summary" }).click();
  await expect(page.getByRole("heading", { name: "Executive Summary" })).toBeVisible();

  await page.getByRole("tab", { name: "Quiz" }).click();
  await page.getByRole("button", { name: "Create quiz" }).click();
  await expect(page.getByText("Question 1 of 3")).toBeVisible();
  await page.getByLabel("Right 1").check();
  await page.getByRole("tab", { name: "Transcript" }).click(); // answers survive a tab change
  await page.getByRole("tab", { name: "Quiz" }).click();
  await expect(page.getByLabel("Right 1")).toBeChecked();
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByLabel("Wrong 2").check();
  await page.getByRole("button", { name: "Next" }).click();
  await expect(page.getByText("1 question left blank")).toBeVisible();
  await page.getByRole("button", { name: "Check answers" }).click();
  await expect(page.getByRole("heading", { name: "You got 1 of 3" })).toBeVisible();
  await expect(page.getByText("33% on the medium level")).toBeVisible();
  await expect(page.getByText("You skipped this one.")).toBeVisible();
  await expect(page.getByText("Because the video says so 2.")).toBeVisible();

  await nav(page).getByRole("link", { name: "Quizzes" }).click();
  await page.getByRole("link", { name: /Me at the zoo/ }).click();
  await expect(page.getByRole("region", { name: "Past attempts" })).toContainText("1 of 3");
});

test("summary length and quiz level can be chosen, and finished ones are kept", async ({ page }) => {
  await register(page);
  await study(page);
  await page.getByRole("tab", { name: "Summary" }).click();
  const length = page.getByLabel("Length");
  await length.selectOption("100");
  await expect(page.getByRole("heading", { name: "No 100-word summary yet" })).toBeVisible();
  await page.getByRole("button", { name: "Create summary" }).click();
  await expect(page.getByText("A summary of about 100 words.")).toBeVisible();

  await length.selectOption("custom");
  await page.getByLabel("Number of words").fill("20");
  await expect(page.getByText("Choose between 50 and 2,000 words.")).toBeVisible();
  await expect(page.getByRole("tabpanel", { name: "Summary" }).getByRole("button", { name: /summary|version/ })).toBeDisabled();
  await page.getByLabel("Number of words").fill("320");
  await page.getByRole("button", { name: "Create summary" }).click();
  await expect(page.getByText("A summary of about 320 words.")).toBeVisible();
  await length.selectOption("standard");
  await expect(page.getByRole("heading", { name: "Executive Summary" })).toBeVisible();

  await page.getByRole("tab", { name: "Quiz" }).click();
  await expect(page.getByRole("heading", { name: "A medium question 1?" })).toBeVisible();
  await page.getByText("Hard", { exact: true }).click();
  await page.getByRole("button", { name: "Create quiz" }).click();
  await expect(page.getByRole("heading", { name: "A hard question 1?" })).toBeVisible();
  await page.getByText("Medium", { exact: true }).click();
  await expect(page.getByRole("heading", { name: "A medium question 1?" })).toBeVisible();
});

test("study notes, flashcard review, progress and exports @mobile", async ({ page }) => {
  test.setTimeout(90_000); // a long journey on purpose
  await register(page);
  await page.goto("/progress");
  await expect(page.getByRole("heading", { name: "Nothing to show yet" })).toBeVisible();
  await study(page, { summary: false, quiz: false });
  await createNotes(page);
  for (const text of ["The speaker introduces the elephants.", "They are really, really long.", "The long nose of an elephant.", "L = 2 × m"]) {
    await expect(page.getByText(text)).toBeVisible();
  }
  await page.getByRole("button", { name: /Play from 0:04 ?Their trunks/ }).click();
  await page.getByRole("tab", { name: "Transcript" }).click();
  await expect(page.getByRole("button", { name: /Play from 0:04/ })).toHaveAttribute("aria-current", "true");

  await page.getByRole("tab", { name: "Cards" }).click();
  await expect(page.getByRole("heading", { name: "2 cards to review" })).toBeVisible();
  await page.getByRole("button", { name: "Start review" }).click();
  const show = page.getByRole("button", { name: "Show answer" });
  await expect(page.getByRole("heading", { name: "What animals are shown?" })).toBeFocused();
  await show.click();
  await page.getByRole("button", { name: "Forgot 10 min" }).click();
  await expect(page.getByRole("heading", { name: "What is cool about them?" })).toBeVisible();
  await show.click();
  await page.getByRole("button", { name: "Easy 3 days" }).click();
  await expect(page.getByRole("heading", { name: "What animals are shown?" })).toBeVisible(); // the forgotten one returns
  await show.click();
  await page.getByRole("button", { name: "Knew it 1 day" }).click();
  await expect(page.getByRole("heading", { name: "All done for now" })).toBeVisible();

  for (const [item, name, magic] of [["PDF (.pdf)", "Me-at-the-zoo-study-pack.pdf", "%PDF"], ["Word (.docx)", "Me-at-the-zoo-study-pack.docx", "PK"]]) {
    await page.getByRole("button", { name: "Export" }).click();
    const waiting = page.waitForEvent("download");
    await page.getByRole("menuitem", { name: item, exact: true }).click();
    const file = await waiting;
    expect(file.suggestedFilename()).toBe(name);
    expect((await readFile(await file.path(), "latin1")).startsWith(magic)).toBe(true);
  }

  await nav(page).getByRole("link", { name: "Progress" }).click();
  await expect(page.getByText("0 of 2 cards mastered")).toBeVisible();
  await page.getByText("Show as a table").click();
  await expect(page.getByRole("row").nth(1).getByRole("cell").nth(1)).toHaveText("3");

  await page.getByRole("link", { name: "Me at the zoo" }).click();
  await page.getByRole("tab", { name: "Notes" }).click();
  await page.getByRole("button", { name: "Write new notes" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Replace notes" }).click();
  await page.getByRole("tab", { name: "Cards" }).click();
  await expect(page.getByRole("heading", { name: "2 cards to review" })).toBeVisible();
  await page.goto("/progress"); // history survives replacing the cards
  await page.getByRole("link", { name: /Review 2 cards/ }).click();
  await expect(page.getByRole("button", { name: "Start review" })).toBeVisible();
});

test("a Hindi video can be translated to English afterwards", async ({ page }) => {
  await register(page);
  await page.goto("/submit");
  await page.getByLabel("YouTube link").fill("https://youtu.be/HINDIVIDEO1");
  await page.getByRole("checkbox", { name: "AI summary" }).click();
  await page.getByRole("checkbox", { name: "Multiple-choice quiz" }).click();
  await page.getByRole("checkbox", { name: "Study notes and flashcards" }).click();
  await page.getByRole("button", { name: "Process video" }).click();
  await expect(page.getByRole("heading", { name: "Your video is ready" })).toBeVisible({ timeout: 25_000 });
  await page.getByRole("link", { name: "Open study page" }).click();
  await page.getByRole("button", { name: "Translate Hindi to English" }).click();
  await expect(page.getByRole("status").filter({ hasText: /Waiting|Starting|Downloading|Translating/ })).toBeVisible();
  await expect(page.getByLabel("Version").locator("option:checked")).toHaveText(/English translation/, { timeout: 15_000 });
  await expect(page.getByRole("button", { name: /Translate Hindi/ })).toHaveCount(0);
  // Notes belong to a transcript: the original's are still there.
  await page.getByLabel("Version").selectOption({ index: 0 });
  await page.getByRole("tab", { name: "Notes" }).click();
  await expect(page.getByRole("heading", { name: "Key takeaways" })).toBeVisible();
});

test("library: save, search, unsave and delete", async ({ page }) => {
  await register(page);
  await nav(page).getByRole("link", { name: "Library" }).click();
  await expect(page.getByRole("heading", { name: "Nothing saved yet" })).toBeVisible();
  await study(page, { summary: false, quiz: false });
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("button", { name: "Saved", exact: true })).toBeVisible();

  await nav(page).getByRole("link", { name: "Library" }).click();
  await expect(page.getByRole("link", { name: /Me at the zoo/ })).toBeVisible();
  await page.getByLabel("Search your library").fill("nothing like it");
  await expect(page.getByRole("heading", { name: "No matches" })).toBeVisible();
  await page.getByLabel("Search your library").fill("JAWED");
  await page.getByRole("button", { name: "Save Me at the zoo" }).click();
  await expect(page.getByRole("heading", { name: "Nothing saved yet" })).toBeVisible();

  await page.getByRole("tab", { name: "All videos" }).click();
  await page.getByRole("button", { name: "Delete Me at the zoo" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Delete video" }).click();
  await expect(page.getByRole("heading", { name: "No videos yet" })).toBeVisible();
});

test("bad links and failed jobs are explained", async ({ page }) => {
  await register(page);
  await page.goto("/submit");
  await page.getByLabel("YouTube link").fill("https://vimeo.com/1");
  await page.getByRole("button", { name: "Process video" }).click();
  await expect(page.getByText("That isn’t a link to a YouTube video.")).toBeVisible();

  await page.getByLabel("YouTube link").fill("https://youtu.be/NODOWNLOAD1");
  await page.getByRole("button", { name: "Process video" }).click();
  await expect(page.getByRole("heading", { name: "This video couldn’t be processed" })).toBeVisible({ timeout: 25_000 });
  await expect(page.getByText("Could not download this video.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();

  await page.goto("/submit");
  await page.getByLabel("YouTube link").fill("https://youtu.be/LLMFAILURE1");
  await page.getByRole("button", { name: "Process video" }).click();
  await expect(page.getByRole("heading", { name: "Only part of this finished" })).toBeVisible({ timeout: 25_000 });
  await page.getByRole("link", { name: "Open study page" }).click();
  await expect(page.getByText("they have really long trunks")).toBeVisible();

  await page.goto("/videos/00000000-0000-0000-0000-000000000000");
  await expect(page.getByRole("heading", { name: "This video isn’t available" })).toBeVisible();
});

test("one user can't open another user's video", async ({ page, browser }) => {
  await register(page);
  await study(page, { summary: false, quiz: false });
  const other = await (await browser.newContext()).newPage();
  await register(other);
  await other.goto(page.url());
  await expect(other.getByRole("heading", { name: "This video isn’t available" })).toBeVisible();
  await other.context().close();
});

test("settings: profile, theme and logging out everywhere", async ({ page, browser }) => {
  const email = await register(page);
  const other = await (await browser.newContext()).newPage();
  await other.goto("/login");
  await other.getByLabel("Email").fill(email);
  await other.getByLabel("Password").fill(PASSWORD);
  await other.getByRole("button", { name: "Log in" }).click();
  await other.waitForURL(/dashboard/);

  await page.goto("/settings");
  await expect(page.getByRole("definition").filter({ hasText: email })).toBeVisible();
  await page.getByRole("radio", { name: "Dark" }).check();
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.getByRole("button", { name: "Log out everywhere" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Log out everywhere" }).click();
  await expect(page).toHaveURL(/\/login/);
  await other.reload();
  await expect(other).toHaveURL(/\/login/);
  await other.context().close();
});

for (const theme of ["light", "dark"] as const) {
  test(`pages pass accessibility checks and fit the screen, ${theme} @mobile`, async ({ page }) => {
    test.setTimeout(90_000);
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    const check = async (name: string) => {
      // YouTube's own iframe isn't ours to fix.
      const { violations } = await new AxeBuilder({ page }).exclude("iframe").analyze();
      expect.soft(violations.map((v) => `${name}: ${v.id} ${v.nodes.map((x) => x.target).join(" ")}`)).toEqual([]);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect.soft(overflow, `${name} scrolls sideways`).toBeLessThanOrEqual(0);
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${test.info().project.name}-${theme}-${name}.png` });
    };
    await page.goto("/");
    await check("landing");
    await page.goto("/login");
    await check("login");
    await register(page);
    await expect(page.getByRole("heading", { name: "No videos yet" })).toBeVisible();
    await check("dashboard-empty");
    await page.goto("/submit");
    await check("submit");
    await study(page);
    await check("workspace");
    for (const tab of ["Summary", "Notes", "Cards", "Quiz", "Chat"]) {
      await page.getByRole("tab", { name: tab }).click();
      await check(`workspace-${tab.toLowerCase()}`);
    }
    await createNotes(page);
    await check("workspace-notes-filled");
    await page.getByRole("tab", { name: "Cards" }).click();
    await page.getByRole("button", { name: "Start review" }).click();
    await page.getByRole("button", { name: "Show answer" }).click();
    await check("workspace-card");
    await page.getByRole("button", { name: /Knew it/ }).click();
    await page.getByRole("tab", { name: "Chat" }).click();
    await page.getByLabel("Your question").fill("Say something wrong about elephants");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.getByText("couldn’t be matched")).toBeVisible();
    await page.getByLabel("Your question").fill("What do these guys have?");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.getByRole("log").locator("strong")).toBeVisible();
    await expect(page.getByRole("button", { name: "Clear chat" })).toBeEnabled();
    await check("workspace-chat-answer");
    for (const [path, heading] of [["dashboard", "Recent videos"], ["library", "Nothing saved yet"], ["quizzes", "Quizzes"], ["progress", "By video"], ["settings", "Profile"]]) {
      await page.goto(`/${path}`);
      await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
      await page.waitForLoadState("networkidle");
      await check(path);
    }
  });
}

test("keyboard: skip link and tabs work without a mouse", async ({ page }) => {
  await register(page);
  await page.goto("/library");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#main")).toBeFocused();
  await expect(nav(page).getByRole("link", { name: "Library" })).toHaveAttribute("aria-current", "page");
  await page.getByRole("tab", { name: "Saved" }).focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("tab", { name: "All videos" })).toHaveAttribute("aria-selected", "true");
});
