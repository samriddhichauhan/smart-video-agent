const HOSTS = ["youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"];

/** Same rules as utils/validators.py, for instant feedback. The API validates again. */
export function youtubeId(input: string): string | null {
  let url: URL;
  try {
    url = new URL(input.trim());
  } catch {
    return null;
  }
  if (url.protocol !== "https:" && url.protocol !== "http:") return null;
  const parts = url.pathname.split("/");
  let id: string | null | undefined;
  if (url.hostname === "youtu.be" || url.hostname === "www.youtu.be") id = parts[1];
  else if (HOSTS.includes(url.hostname)) {
    if (url.pathname === "/watch") id = url.searchParams.get("v");
    else if (["shorts", "embed", "live", "v"].includes(parts[1])) id = parts[2];
  }
  return id && /^[\w-]{11}$/.test(id) ? id : null;
}

export const thumbnail = (id: string) => `https://i.ytimg.com/vi/${id}/mqdefault.jpg`;
