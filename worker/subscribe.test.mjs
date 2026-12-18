// Local tests for the signup Worker. No network: global fetch is replaced.
// Run with: node --test worker/subscribe.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import worker, { sanitizeSource, isAttributeError } from "./subscribe.js";

const ENV = { RECAPTCHA_SECRET: "s", BREVO_API_KEY: "k", BREVO_LIST_ID: "7" };
const MISSING_ATTRIBUTE = JSON.stringify({ code: "invalid_parameter", message: "Attribute SIGNUP_SOURCE does not exist" });

function resp(status, body = "") {
  return new Response(status === 204 ? null : body, { status });
}

// Runs one signup against scripted Brevo replies; returns the reply and the Brevo request bodies.
async function signup(body, brevoReplies) {
  const sent = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    if (String(url).includes("recaptcha")) {
      return new Response(JSON.stringify({ success: true, score: 0.9, action: "subscribe" }));
    }
    assert.equal(String(url), "https://api.brevo.com/v3/contacts");
    sent.push(JSON.parse(init.body));
    const next = brevoReplies.shift();
    assert.ok(next, "unexpected extra Brevo call");
    return next;
  };
  const realError = console.error;
  console.error = () => {};
  try {
    const r = await worker.fetch(
      new Request("https://w.example/", {
        method: "POST",
        headers: { "Content-Type": "application/json", Origin: "https://www.christiancurator.com" },
        body: JSON.stringify(body),
      }),
      ENV,
      {}
    );
    return { status: r.status, data: await r.json(), sent };
  } finally {
    globalThis.fetch = realFetch;
    console.error = realError;
  }
}

const PLAIN = { email: "reader@example.com", listIds: [7], updateEnabled: true };

test("sanitizeSource keeps a short machine label", () => {
  assert.equal(sanitizeSource("  Topic:Prayer "), "topic:prayer");
  assert.equal(sanitizeSource("home-top"), "home-top");
  assert.equal(sanitizeSource("edition:2026-12-18"), "edition:2026-12-18");
  assert.equal(sanitizeSource("a b<script>c"), "abscriptc");
  assert.equal(sanitizeSource("x".repeat(200)).length, 64);
  for (const bad of [undefined, null, 5, {}, ["about"], "", "   ", "!!!"]) {
    assert.equal(sanitizeSource(bad), "");
  }
});

test("isAttributeError reads a missing attribute, never a duplicate", () => {
  assert.equal(isAttributeError(MISSING_ATTRIBUTE), true);
  assert.equal(isAttributeError('{"code":"duplicate_parameter","message":"Contact already exist"}'), false);
  assert.equal(isAttributeError('{"code":"duplicate_parameter","message":"attribute SMS is already used"}'), false);
  assert.equal(isAttributeError('{"code":"invalid_parameter","message":"Invalid email address"}'), false);
  assert.equal(isAttributeError(""), false);
});

test("no source: the Brevo body is exactly the old one", async () => {
  const r = await signup({ email: "Reader@Example.com", token: "t", honeypot: "" }, [resp(201, "{}")]);
  assert.deepEqual(r.data, { success: true });
  assert.deepEqual(r.sent, [PLAIN]);
});

test("a junk or non-string source is ignored", async () => {
  for (const source of [42, "!!!", "", null]) {
    const r = await signup({ email: "reader@example.com", token: "t", source }, [resp(201, "{}")]);
    assert.deepEqual(r.sent, [PLAIN]);
  }
});

test("a source is stored as SIGNUP_SOURCE", async () => {
  const r = await signup({ email: "reader@example.com", token: "t", source: " About " }, [resp(204)]);
  assert.deepEqual(r.data, { success: true });
  assert.deepEqual(r.sent, [{ ...PLAIN, attributes: { SIGNUP_SOURCE: "about" } }]);
});

test("a missing attribute never breaks the signup: one retry without attributes", async () => {
  const r = await signup({ email: "reader@example.com", token: "t", source: "about" },
    [resp(400, MISSING_ATTRIBUTE), resp(201, "{}")]);
  assert.equal(r.status, 200);
  assert.deepEqual(r.data, { success: true });
  assert.deepEqual(r.sent, [{ ...PLAIN, attributes: { SIGNUP_SOURCE: "about" } }, PLAIN]);
});

test("the retry's own result decides: duplicate, then failure", async () => {
  const dup = await signup({ email: "reader@example.com", token: "t", source: "about" },
    [resp(400, MISSING_ATTRIBUTE), resp(400, '{"code":"duplicate_parameter"}')]);
  assert.deepEqual(dup.data, { success: true, alreadySubscribed: true });
  const fail = await signup({ email: "reader@example.com", token: "t", source: "about" },
    [resp(400, MISSING_ATTRIBUTE), resp(500, "boom")]);
  assert.equal(fail.status, 500);
  assert.equal(fail.sent.length, 2);
});

test("a duplicate or an unrelated error is not retried", async () => {
  const dup = await signup({ email: "reader@example.com", token: "t", source: "about" },
    [resp(400, '{"code":"duplicate_parameter","message":"Contact already exist"}')]);
  assert.deepEqual(dup.data, { success: true, alreadySubscribed: true });
  assert.equal(dup.sent.length, 1);
  const other = await signup({ email: "reader@example.com", token: "t", source: "about" },
    [resp(400, '{"code":"invalid_parameter","message":"Invalid email address"}')]);
  assert.equal(other.status, 500);
  assert.equal(other.sent.length, 1);
});

test("the honeypot still answers success without calling Brevo", async () => {
  const r = await signup({ email: "reader@example.com", token: "t", honeypot: "x", source: "about" }, []);
  assert.deepEqual(r.data, { success: true });
  assert.equal(r.sent.length, 0);
});
