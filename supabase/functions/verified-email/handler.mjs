import { timingSafeEqual } from "node:crypto";

const callers = {
  hvemsigereu: "VERIFIED_EMAIL_HVEMSIGEREU_KEY",
  nexteu: "VERIFIED_EMAIL_NEXTEU_KEY",
};
const keyPattern = /^[a-f0-9]{64}$/;
const uuidPattern = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i;
const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const encoder = new TextEncoder();

function respond(status, body = null) {
  return new Response(body === null ? null : JSON.stringify(body), {
    status,
    headers: {
      "Cache-Control": "private, no-store",
      "Content-Type": "application/json",
    },
  });
}

async function smallJson(body, maxBytes, signal) {
  if (!body) throw new Error("Missing body");
  const reader = body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  const cancel = () => { void reader.cancel().catch(() => {}); };
  signal.addEventListener("abort", cancel, { once: true });
  try {
    let count = 0;
    let json = "";
    for (;;) {
      signal.throwIfAborted();
      const { value, done } = await reader.read();
      if (done) return JSON.parse(json + decoder.decode());
      count += value.byteLength;
      if (count > maxBytes) {
        cancel();
        throw new Error("Body too large");
      }
      json += decoder.decode(value, { stream: true });
    }
  } finally {
    signal.removeEventListener("abort", cancel);
    reader.releaseLock();
  }
}

function verifiedEmail(user, id, now) {
  const confirmedAt = Date.parse(user?.email_confirmed_at);
  const bannedUntil = user?.banned_until == null ? 0 : Date.parse(user.banned_until);
  if (user?.id?.toLowerCase() !== id || user.deleted_at != null ||
      user.is_anonymous === true || !(bannedUntil <= now) || !(confirmedAt <= now)) {
    return null;
  }
  const email = user.email;
  return typeof email === "string" && email.length <= 254 && emailPattern.test(email) ? email : null;
}

export function createVerifiedEmailHandler({
  env,
  fetchAdmin = fetch,
  now = Date.now,
  timeoutMs = 2500,
  maxPerMinute = 40,
}) {
  // Per isolate and caller. A request can cause at most one Admin lookup.
  const rate = new Map();

  async function lookup(request, signal) {
    let id;
    try {
      const body = await smallJson(request.body, 128, signal);
      if (!body || Object.keys(body).length !== 1 || typeof body.id !== "string" ||
          !uuidPattern.test(body.id)) return respond(400);
      id = body.id.toLowerCase();
    } catch {
      return respond(signal.aborted ? 503 : 400);
    }

    try {
      const url = new URL(env("SUPABASE_URL"));
      const adminKey = env("SUPABASE_SERVICE_ROLE_KEY");
      // The Supabase CLI can inject its internal HTTP gateway.
      const localGateway = url.protocol === "http:" && ["kong", "127.0.0.1", "localhost"].includes(url.hostname);
      if (!adminKey || (url.protocol !== "https:" && !localGateway) ||
          url.username || url.password) return respond(503);
      const endpoint = new URL("/auth/v1/admin/users/" + id, url);
      signal.throwIfAborted();
      const result = await fetchAdmin(endpoint, {
        headers: { apikey: adminKey, Authorization: "Bearer " + adminKey },
        redirect: "error",
        cache: "no-store",
        signal,
      });
      if (result.status === 404) return respond(404);
      if (!result.ok) return respond(503);
      const user = await smallJson(result.body, 64 * 1024, signal);
      const email = verifiedEmail(user, id, now());
      return email ? respond(200, { email }) : respond(404);
    } catch {
      return respond(503);
    }
  }

  return async function handler(request) {
    if (request.method !== "POST") return respond(405);
    const caller = request.headers.get("x-caller-app");
    const slot = Object.hasOwn(callers, caller) ? callers[caller] : null;
    const match = /^Bearer ([a-f0-9]{64})$/.exec(request.headers.get("authorization") ?? "");
    if (!slot || !match) return respond(401);

    const current = env(slot) ?? "";
    const previous = env(slot + "_PREVIOUS") ?? "";
    if (!keyPattern.test(current) || (previous && !keyPattern.test(previous))) return respond(401);
    const otherSlot = caller === "hvemsigereu" ? callers.nexteu : callers.hvemsigereu;
    if ([env(otherSlot), env(otherSlot + "_PREVIOUS")].some((key) => key && (key === current || key === previous))) {
      return respond(401);
    }
    const supplied = encoder.encode(match[1]);
    const currentMatches = timingSafeEqual(supplied, encoder.encode(current));
    const previousMatches = previous ? timingSafeEqual(supplied, encoder.encode(previous)) : false;
    if (!currentMatches && !previousMatches) return respond(401);

    if (request.headers.get("content-type")?.split(";")[0].trim() !== "application/json") {
      return respond(415);
    }
    const minute = Math.floor(now() / 60_000);
    const previousRate = rate.get(caller);
    const count = previousRate?.minute === minute ? previousRate.count + 1 : 1;
    if (count > maxPerMinute) return respond(429);
    rate.set(caller, { minute, count });

    const controller = new AbortController();
    let timer;
    try {
      return await Promise.race([
        new Promise((resolve) => {
          timer = setTimeout(() => {
            controller.abort();
            resolve(respond(503));
          }, timeoutMs);
        }),
        lookup(request, controller.signal),
      ]);
    } finally {
      clearTimeout(timer);
    }
  };
}
