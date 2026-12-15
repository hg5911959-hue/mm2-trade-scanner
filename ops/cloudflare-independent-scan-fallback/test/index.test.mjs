import test from "node:test";
import assert from "node:assert/strict";
import { runFallback } from "../src/index.mjs";

const NOW = Date.parse("2026-12-16T00:00:00.000Z");
const env = { GITHUB_REPOSITORY: "hg5911959-hue/mm2-trade-scanner", GITHUB_TOKEN: "test-token" };

function response(body, status = 200) {
  if (status === 204) return new Response(null, { status });
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

function fakeGitHub({ state = "active", runs = [] } = {}) {
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    calls.push({ url: String(url), init });
    if (String(url).endsWith("/actions/workflows?per_page=100")) {
      return response({ workflows: [{ id: 417820005, path: ".github/workflows/scan-scheduler.yml" }] });
    }
    if (String(url).endsWith("/actions/workflows/417820005")) return response({ state });
    if (String(url).includes("/actions/workflows/417820005/runs?")) return response({ workflow_runs: runs });
    if (String(url).endsWith("/actions/workflows/417820005/dispatches")) return response(null, 204);
    throw new Error(`Unexpected test URL: ${url}`);
  };
  return { fetchImpl, calls };
}

function success(ageMinutes = 40) {
  return {
    id: 52, head_branch: "main", event: "schedule", status: "completed", conclusion: "success",
    completed_at: new Date(NOW - ageMinutes * 60_000).toISOString(),
  };
}

test("dispatches a live chained recovery when last successful scan is stale", async () => {
  const fake = fakeGitHub({ runs: [success(40)] });
  const result = await runFallback(env, { fetchImpl: fake.fetchImpl, now: NOW });
  assert.equal(result.action, "dispatched");
  assert.equal(result.latestSuccessfulRunId, 52);
  const dispatch = fake.calls.find((call) => call.init.method === "POST");
  assert.ok(dispatch);
  assert.deepEqual(JSON.parse(dispatch.init.body), {
    ref: "main", inputs: { dry_run: "false", auto_chain: "true" },
  });
});

test("does not dispatch while a mainline scan is queued or running", async () => {
  for (const status of ["queued", "in_progress"]) {
    const fake = fakeGitHub({ runs: [success(90), { id: 53, head_branch: "main", event: "schedule", status }] });
    const result = await runFallback(env, { fetchImpl: fake.fetchImpl, now: NOW });
    assert.equal(result.reason, "scan_already_active");
    assert.equal(fake.calls.some((call) => call.init.method === "POST"), false);
  }
});

test("does not dispatch while the latest success is fresh", async () => {
  const fake = fakeGitHub({ runs: [success(12)] });
  const result = await runFallback(env, { fetchImpl: fake.fetchImpl, now: NOW });
  assert.equal(result.reason, "latest_success_is_fresh");
  assert.equal(fake.calls.some((call) => call.init.method === "POST"), false);
});

test("respects recent manual-dispatch cooldown", async () => {
  const fake = fakeGitHub({ runs: [success(90), {
    id: 54, head_branch: "main", event: "workflow_dispatch",
    display_title: "MM2 Scanner Scheduler · live",
    status: "completed", conclusion: "failure",
    created_at: new Date(NOW - 5 * 60_000).toISOString(),
  }] });
  const result = await runFallback(env, { fetchImpl: fake.fetchImpl, now: NOW });
  assert.equal(result.reason, "dispatch_cooldown");
  assert.equal(fake.calls.some((call) => call.init.method === "POST"), false);
});

test("does not treat a successful dry-run as a production scan", async () => {
  const fake = fakeGitHub({ runs: [
    success(90),
    {
      id: 55,
      head_branch: "main",
      event: "workflow_dispatch",
      display_title: "MM2 Scanner Scheduler · dry-run",
      status: "completed",
      conclusion: "success",
      completed_at: new Date(NOW - 2 * 60_000).toISOString(),
    },
  ] });
  const result = await runFallback(env, { fetchImpl: fake.fetchImpl, now: NOW });
  assert.equal(result.action, "dispatched");
  assert.equal(result.latestSuccessfulRunId, 52);
});

test("a recent dry-run does not block production recovery cooldown", async () => {
  const fake = fakeGitHub({ runs: [
    success(90),
    {
      id: 56,
      head_branch: "main",
      event: "workflow_dispatch",
      display_title: "MM2 Scanner Scheduler · dry-run",
      status: "completed",
      conclusion: "success",
      created_at: new Date(NOW - 2 * 60_000).toISOString(),
    },
  ] });
  const result = await runFallback(env, { fetchImpl: fake.fetchImpl, now: NOW });
  assert.equal(result.action, "dispatched");
});

test("respects manual workflow disable", async () => {
  const fake = fakeGitHub({ state: "disabled_manually", runs: [success(90)] });
  const result = await runFallback(env, { fetchImpl: fake.fetchImpl, now: NOW });
  assert.equal(result.reason, "workflow_not_active");
  assert.equal(fake.calls.some((call) => call.url.includes("/runs?")), false);
});

test("fails closed without a successful mainline run", async () => {
  const fake = fakeGitHub({ runs: [{ id: 9, head_branch: "feature", event: "pull_request", conclusion: "success", status: "completed" }] });
  const result = await runFallback(env, { fetchImpl: fake.fetchImpl, now: NOW });
  assert.equal(result.reason, "no_verified_successful_scan");
  assert.equal(fake.calls.some((call) => call.init.method === "POST"), false);
});

test("fails closed on a future-dated success", async () => {
  const future = { ...success(40), completed_at: new Date(NOW + 60_000).toISOString() };
  const fake = fakeGitHub({ runs: [future] });
  const result = await runFallback(env, { fetchImpl: fake.fetchImpl, now: NOW });
  assert.equal(result.reason, "latest_success_timestamp_is_in_the_future");
  assert.equal(fake.calls.some((call) => call.init.method === "POST"), false);
});

test("rejects missing configuration and GitHub API errors", async () => {
  await assert.rejects(() => runFallback({}, { fetchImpl: async () => response({}) }), /GITHUB_REPOSITORY/);
  await assert.rejects(() => runFallback({ GITHUB_REPOSITORY: env.GITHUB_REPOSITORY }, { fetchImpl: async () => response({}) }), /GITHUB_TOKEN/);
  await assert.rejects(() => runFallback(env, { now: NOW, fetchImpl: async () => response({}, 403) }), /HTTP 403/);
});
