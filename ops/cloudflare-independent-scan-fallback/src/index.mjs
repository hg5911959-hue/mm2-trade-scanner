const STALE_MINUTES = 25;
const DISPATCH_COOLDOWN_MINUTES = 20;
const MAIN = "main";
const WORKFLOW_PATH = ".github/workflows/scan-scheduler.yml";
const LIVE_EVENTS = new Set(["schedule", "workflow_dispatch", "push"]);

function timestamp(value) {
  if (typeof value !== "string" || !value.trim()) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function isMainRun(run) {
  return run && typeof run === "object" && run.head_branch === MAIN && LIVE_EVENTS.has(run.event);
}

function isDryRunDispatch(run) {
  if (run?.event !== "workflow_dispatch") return false;
  const title = String(run.display_title || run.name || "").toLowerCase();
  // Missing/ambiguous dispatch labels are not trusted as production scans.
  return title.includes("dry-run") || title.includes("dry run") ||
    (!title.includes("live") && !title.includes("chain"));
}

async function github(fetcher, url, token, init = {}) {
  const response = await fetcher(url, {
    ...init,
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "MM2-Independent-Fallback-Scheduler",
      ...(init.headers || {}),
    },
  });
  if (!response.ok) throw new Error(`GitHub API request failed with HTTP ${response.status}`);
  if (response.status === 204) return null;
  try {
    return await response.json();
  } catch {
    throw new Error("GitHub API returned invalid JSON");
  }
}

const skip = (reason, details = {}) => ({ action: "skipped", reason, ...details });

export async function runFallback(env, options = {}) {
  const repository = String(env?.GITHUB_REPOSITORY || "").trim();
  const token = String(env?.GITHUB_TOKEN || "").trim();
  if (!/^[^/\s]+\/[^/\s]+$/.test(repository)) throw new Error("GITHUB_REPOSITORY must be owner/repository");
  if (!token) throw new Error("GITHUB_TOKEN secret is not configured");

  const fetcher = options.fetchImpl || globalThis.fetch;
  const now = options.now ?? Date.now();
  const staleMinutes = options.staleMinutes ?? STALE_MINUTES;
  const cooldownMinutes = options.cooldownMinutes ?? DISPATCH_COOLDOWN_MINUTES;
  if (typeof fetcher !== "function") throw new Error("fetch implementation is unavailable");
  if (!Number.isFinite(now) || now <= 0) throw new Error("clock value is invalid");
  if (!Number.isFinite(staleMinutes) || staleMinutes < 1 || !Number.isFinite(cooldownMinutes) || cooldownMinutes < 1) {
    throw new Error("fallback timing configuration is invalid");
  }

  const base = `https://api.github.com/repos/${repository}`;
  const workflows = await github(fetcher, `${base}/actions/workflows?per_page=100`, token);
  const workflow = workflows?.workflows?.find((entry) => entry?.path === WORKFLOW_PATH);
  if (!workflow?.id) throw new Error("scan-scheduler workflow was not found");

  const status = await github(fetcher, `${base}/actions/workflows/${workflow.id}`, token);
  if (status?.state !== "active") return skip("workflow_not_active", { workflowState: status?.state || "unknown" });

  const payload = await github(
    fetcher,
    `${base}/actions/workflows/${workflow.id}/runs?per_page=100&branch=${MAIN}`,
    token,
  );
  if (!Array.isArray(payload?.workflow_runs)) throw new Error("GitHub returned an invalid workflow-runs collection");
  const runs = payload.workflow_runs.filter(isMainRun);
  const active = runs.find((run) => run.status === "queued" || run.status === "in_progress");
  if (active) return skip("scan_already_active", { activeRunId: active.id ?? null });

  const recentDispatch = runs
    .filter((run) => run.event === "workflow_dispatch" && !isDryRunDispatch(run))
    .map((run) => ({ run, created: timestamp(run.created_at) }))
    .filter(({ created }) => created !== null && now - created < cooldownMinutes * 60_000)
    .sort((a, b) => b.created - a.created)[0];
  if (recentDispatch) return skip("dispatch_cooldown", { recentDispatchRunId: recentDispatch.run.id ?? null });

  const success = runs
    .filter((run) => run.status === "completed" && run.conclusion === "success" && !isDryRunDispatch(run))
    .map((run) => ({ run, completed: timestamp(run.completed_at || run.updated_at) }))
    .filter(({ completed }) => completed !== null)
    .sort((a, b) => b.completed - a.completed)[0];
  if (!success) return skip("no_verified_successful_scan");

  const ageMs = now - success.completed;
  if (ageMs < 0) return skip("latest_success_timestamp_is_in_the_future");
  const ageMinutes = ageMs / 60_000;
  if (ageMinutes < staleMinutes) {
    return skip("latest_success_is_fresh", {
      latestSuccessfulRunId: success.run.id ?? null,
      ageMinutes: Number(ageMinutes.toFixed(2)),
    });
  }

  await github(fetcher, `${base}/actions/workflows/${workflow.id}/dispatches`, token, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ref: MAIN, inputs: { dry_run: "false", auto_chain: "true" } }),
  });

  return {
    action: "dispatched",
    reason: "successful_scan_is_stale",
    workflowId: workflow.id,
    latestSuccessfulRunId: success.run.id ?? null,
    ageMinutes: Number(ageMinutes.toFixed(2)),
  };
}

export default {
  async fetch(request) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/health") {
      return new Response("ok", { status: 200, headers: { "content-type": "text/plain; charset=utf-8" } });
    }
    return new Response("Not found", { status: 404 });
  },
  scheduled(_controller, env, context) {
    context.waitUntil(
      runFallback(env)
        .then((result) => console.log(JSON.stringify(result)))
        .catch((error) => console.error(JSON.stringify({ action: "error", message: error.message }))),
    );
  },
};
