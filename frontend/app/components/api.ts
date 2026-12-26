export async function csrfHeader(): Promise<Record<string, string>> {
  const response = await fetch("/api/backend/auth/csrf", {
    credentials: "same-origin",
    cache: "no-store",
  });
  if (!response.ok) throw new Error("We couldn’t verify this request. Please try again.");
  const prefix = "twiggy_csrf=";
  const cookie = document.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(prefix));
  const token = cookie ? decodeURIComponent(cookie.slice(prefix.length)) : "";
  if (!token) throw new Error("We couldn’t verify this request. Refresh the page and try again.");
  return { "X-CSRF-Token": token };
}
