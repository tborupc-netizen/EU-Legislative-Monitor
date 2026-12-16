import assert from "node:assert/strict";
import test from "node:test";

import { createVerifiedEmailHandler } from "../../supabase/functions/verified-email/handler.mjs";

const owner = "65c17515-4f75-435c-aab9-d33fd390e3ad";
const other = "6815b04a-81a2-4c54-9ca4-b2b29c06723c";
const keys = {
  VERIFIED_EMAIL_HVEMSIGEREU_KEY: "a".repeat(64),
  VERIFIED_EMAIL_HVEMSIGEREU_KEY_PREVIOUS: "b".repeat(64),
  VERIFIED_EMAIL_NEXTEU_KEY: "c".repeat(64),
  SUPABASE_URL: "https://auth.example.invalid",
  SUPABASE_SERVICE_ROLE_KEY: "admin-fixture",
};
const verified = { id: owner, email: "current@example.invalid", email_confirmed_at: "2026-01-01" };
const now = () => Date.parse("2026-02-01");

function request({ key = keys.VERIFIED_EMAIL_HVEMSIGEREU_KEY, caller = "hvemsigereu",
  body = JSON.stringify({ id: owner }), method = "POST" } = {}) {
  const headers = { "Content-Type": "application/json", "x-caller-app": caller };
  if (key) headers.Authorization = "Bearer " + key;
  return new Request("https://auth.example.invalid/functions/v1/verified-email", {
    method, headers, body: method === "POST" ? body : undefined,
  });
}

function fixture({ user = verified, configuration = keys, ...options } = {}) {
  const requests = [];
  const handler = createVerifiedEmailHandler({
    env: (name) => configuration[name], now, ...options,
    fetchAdmin: options.fetchAdmin ?? (async (url, init) => {
      requests.push({ url, init });
      return Response.json(user);
    }),
  });
  return { handler, requests };
}

test("scopes the lookup to one user and exposes only the current address", async () => {
  const { handler, requests } = fixture({ user: { ...verified, new_email: "pending@example.invalid", role: "authenticated" } });
  const result = await handler(request());
  assert.equal(result.status, 200);
  assert.equal(result.headers.get("cache-control"), "private, no-store");
  assert.deepEqual(await result.json(), { email: verified.email });
  assert.equal(requests.length, 1);
  assert.equal(requests[0].url.pathname, "/auth/v1/admin/users/" + owner);
  assert.equal(requests[0].init.headers.Authorization, "Bearer admin-fixture");
});

test("rejects missing, invalid and wrong-app credentials before any Admin call", async () => {
  const { handler, requests } = fixture();
  for (const settings of [{ key: null }, { key: "not-the-key" }, { key: keys.VERIFIED_EMAIL_NEXTEU_KEY }, { caller: "constructor" }]) {
    assert.equal((await handler(request(settings))).status, 401);
  }
  assert.equal(requests.length, 0);
});

test("supports separately scoped keys and the previous key during rotation", async () => {
  const { handler } = fixture();
  assert.equal((await handler(request({ key: keys.VERIFIED_EMAIL_HVEMSIGEREU_KEY_PREVIOUS }))).status, 200);
  assert.equal((await handler(request({ caller: "nexteu", key: keys.VERIFIED_EMAIL_NEXTEU_KEY }))).status, 200);
  assert.equal((await handler(request({ caller: "nexteu", key: keys.VERIFIED_EMAIL_HVEMSIGEREU_KEY }))).status, 401);
  const duplicated = fixture({
    configuration: { ...keys, VERIFIED_EMAIL_NEXTEU_KEY: keys.VERIFIED_EMAIL_HVEMSIGEREU_KEY }
  });
  assert.equal((await duplicated.handler(request())).status, 401);
  assert.equal(duplicated.requests.length, 0);
});

test("bounds inputs, methods and authenticated request rate", async () => {
  const { handler, requests } = fixture({ maxPerMinute: 4 });
  assert.equal((await handler(request({ method: "GET" }))).status, 405);
  for (const body of [JSON.stringify({ id: owner, email: "abc@example.invalid" }), JSON.stringify({ id: [owner, other] }), " ".repeat(128) + "{}"]) {
    assert.equal((await handler(request({ body }))).status, 400);
  }
  assert.equal((await handler(request())).status, 200);
  assert.equal((await handler(request())).status, 429);
  assert.equal(requests.length, 1);
});

test("does not return mismatched, unconfirmed, banned, anonymous or deleted identities", async () => {
  for (const values of [{ id: other }, { email_confirmed_at: null }, { banned_until: "2030-01-01" },
    { is_anonymous: true }, { deleted_at: "2026-01-02" }, { email: null }]) {
    const { handler } = fixture({ user: { ...verified, ...values } });
    assert.equal((await handler(request())).status, 404);
  }
  const { handler } = fixture({ fetchAdmin: async () => new Response(null, { status: 404 }) });
  assert.equal((await handler(request())).status, 404);
});

test("fails closed on missing configuration, provider errors and deadlines", async () => {
  const noKey = fixture({ configuration: { ...keys, VERIFIED_EMAIL_HVEMSIGEREU_KEY: undefined } });
  assert.equal((await noKey.handler(request())).status, 401);
  assert.equal(noKey.requests.length, 0);
  const noAdmin = fixture({ configuration: { ...keys, SUPABASE_SERVICE_ROLE_KEY: undefined } });
  assert.equal((await noAdmin.handler(request())).status, 503);
  assert.equal(noAdmin.requests.length, 0);
  for (const fetchAdmin of [async () => Response.json({}, { status: 401 }), () => new Promise(() => {})]) {
    const { handler } = fixture({ fetchAdmin, timeoutMs: 15 });
    assert.equal((await handler(request())).status, 503);
  }
});
