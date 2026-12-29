const $ = (selector) => document.querySelector(selector);

const elements = {
  workspacePath: $("#workspacePath"),
  validateButton: $("#validateButton"),
  workspaceState: $("#workspaceState"),
  objective: $("#objective"),
  charCount: $("#charCount"),
  maxAttempts: $("#maxAttempts"),
  runButton: $("#runButton"),
  runId: $("#runId"),
  statusLabel: $("#statusLabel"),
  statusDetail: $("#statusDetail"),
  statusOrb: $("#statusOrb"),
  progressBar: $("#progressBar"),
  patchEmpty: $("#patchEmpty"),
  patchContainer: $("#patchContainer"),
  patchText: $("#patchText"),
  patchFooter: $("#patchFooter"),
  patchHash: $("#patchHash"),
  changedFiles: $("#changedFiles"),
  copyPatchButton: $("#copyPatchButton"),
  approveButton: $("#approveButton"),
  rollbackButton: $("#rollbackButton"),
  approvalNote: $("#approvalNote"),
  attemptList: $("#attemptList"),
  attemptCount: $("#attemptCount"),
  testBadge: $("#testBadge"),
  validationOutput: $("#validationOutput"),
  toast: $("#toast"),
};

let activeRun = null;
let lastApprovedRunId = null;
let toastTimer = null;

function toast(message, isError = false) {
  elements.toast.textContent = message;
  elements.toast.style.borderColor = isError ? "#87555b" : "#416d5d";
  elements.toast.style.background = isError ? "#2b191d" : "#14271f";
  elements.toast.classList.add("show");
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => elements.toast.classList.remove("show"), 3600);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || `Request failed (${response.status})`);
  return payload;
}

function setStatus(label, detail, state = "idle", progress = 0) {
  elements.statusLabel.textContent = label;
  elements.statusDetail.textContent = detail;
  elements.statusOrb.className = `status-orb ${state}`;
  elements.progressBar.style.width = `${progress}%`;
}


function renderDiff(diff) {
  elements.patchText.replaceChildren();
  const lines = diff.split("\n");
  for (const line of lines) {
    const span = document.createElement("span");
    span.textContent = line || " ";
    if (line.startsWith("+")) span.className = "add";
    else if (line.startsWith("-")) span.className = "remove";
    else if (/^(diff --git|index |@@|\\ No newline)/.test(line)) span.className = "meta";
    elements.patchText.append(span);
  }
  elements.patchEmpty.classList.toggle("hidden", Boolean(diff));
  elements.patchContainer.classList.toggle("hidden", !diff);
  elements.patchFooter.classList.toggle("hidden", !diff);
  elements.copyPatchButton.disabled = !diff;
}

function renderAttempts(attempts = []) {
  elements.attemptCount.textContent = String(attempts.length);
  elements.attemptList.replaceChildren();
  if (!attempts.length) {
    const empty = document.createElement("div");
    empty.className = "empty-inline";
    empty.textContent = "No attempts recorded yet.";
    elements.attemptList.append(empty);
    return;
  }
  for (const attempt of attempts) {
    const row = document.createElement("div");
    row.className = "attempt-item";
    const number = document.createElement("span");
    number.className = "attempt-number";
    number.textContent = String(attempt.number).padStart(2, "0");
    const description = document.createElement("span");
    description.className = "attempt-description";
    description.textContent = attempt.test?.passed ? "Patch passed validation" : (attempt.error || "Patch generated; awaiting result");
    const state = document.createElement("span");
    state.className = `attempt-state ${attempt.test?.passed === false || attempt.validation === "failed" ? "fail" : ""}`;
    state.textContent = attempt.test?.passed ? "PASS" : (attempt.validation === "failed" ? "RETRY" : "CHECK");
    row.append(number, description, state);
    elements.attemptList.append(row);
  }
}

function renderRun(run) {
  activeRun = run;
  if (run.id) window.localStorage.setItem("codeforge:last-run", run.id);
  elements.runId.textContent = run.id ? `RUN ${run.id.slice(0, 8).toUpperCase()}` : "NO ACTIVE RUN";
  const patch = run.patch || "";
  renderDiff(patch);
  elements.patchHash.textContent = run.patch_sha256 ? `${run.patch_sha256.slice(0, 20)}…` : "—";
  elements.changedFiles.textContent = (run.changed_paths || []).map((path) => `• ${path}`).join("  ");
  renderAttempts(run.attempts || []);

  const result = run.test_result || {};
  const output = [result.stdout, result.stderr].filter(Boolean).join("\n").trim();
  elements.validationOutput.textContent = output || run.error || "No sandbox output available.";
  elements.testBadge.textContent = result.passed ? "PASS" : (run.status === "failed" ? "FAILED" : "WAITING");
  elements.testBadge.className = `output-badge ${result.passed ? "pass" : run.status === "failed" ? "fail" : ""}`;

  const isReview = run.status === "ready_for_review";
  const isApproved = run.status === "approved";
  const isRolledBack = run.status === "rolled_back";
  const isFailed = run.status === "failed";
  if (isApproved) lastApprovedRunId = run.id;
  if (isRolledBack && lastApprovedRunId === run.id) lastApprovedRunId = null;
  const taskMatchesCurrentForm =
    elements.workspacePath.value.trim() === run.project_path &&
    elements.objective.value.trim() === run.objective;
  elements.approveButton.disabled = !isReview || !taskMatchesCurrentForm;
  elements.rollbackButton.disabled = !lastApprovedRunId;
  elements.approvalNote.textContent = isApproved
    ? "Patch applied. Rollback is available while the workspace remains unchanged."
    : isRolledBack
      ? "Rollback verified. The workspace matches its pre-approval fingerprint."
      : isReview
        ? "Tests passed. Review the complete diff, then approve to apply it to your project."
        : isFailed
          ? (run.error || "No validated patch is available. Check the attempt log and output.")
          : "Approval is explicit. The patch hash and workspace snapshot are rechecked before any file is changed.";

  if (isReview) setStatus("Ready for human review", "The patch passed sandbox validation. Your project is still unchanged.", "success", 80);
  else if (isApproved) setStatus("Patch applied", "The reviewed patch is now in your workspace. A verified backup is available for rollback.", "success", 100);
  else if (isRolledBack) setStatus("Rollback complete", "The project was restored and its original fingerprint verified.", "success", 100);
  else if (isFailed) setStatus("Run needs attention", run.error || "The agent did not produce a passing patch.", "error", 100);
  else setStatus("Run in progress", "CodeForge is working through the bounded repair workflow.", "running", 45);
}

async function validateWorkspace() {
  const path = elements.workspacePath.value.trim();
  if (!path) return toast("Enter a project directory first.", true);
  elements.validateButton.disabled = true;
  elements.workspaceState.className = "field-hint";
  elements.workspaceState.textContent = "Checking access and fingerprint…";
  try {
    const result = await api("/api/workspaces/validate", {
      method: "POST", body: JSON.stringify({ path }),
    });
    elements.workspacePath.value = result.path;
    window.localStorage.setItem("codeforge:workspace", result.path);
    refreshApprovalEligibility();
    elements.workspaceState.className = "field-hint valid";
    elements.workspaceState.textContent = `Workspace verified · ${result.fingerprint.slice(0, 12)}…`;
    toast("Workspace is accessible and inside your allowed roots.");
  } catch (error) {
    elements.workspaceState.className = "field-hint invalid";
    elements.workspaceState.textContent = error.message;
    toast(error.message, true);
  } finally {
    elements.validateButton.disabled = false;
  }
}

async function startRun() {
  const path = elements.workspacePath.value.trim();
  const objective = elements.objective.value.trim();
  if (!path) return toast("Enter and validate a project directory.", true);
  if (objective.length < 5) return toast("Describe the requested change in at least 5 characters.", true);
  activeRun = null;
  elements.approveButton.disabled = true;
  elements.copyPatchButton.disabled = true;
  elements.patchHash.textContent = "—";
  elements.changedFiles.textContent = "";
  renderDiff("");
  renderAttempts([]);
  elements.testBadge.textContent = "WAITING";
  elements.testBadge.className = "output-badge";
  elements.validationOutput.textContent = "Waiting for sandbox validation…";
  elements.rollbackButton.disabled = !lastApprovedRunId;
  elements.runButton.disabled = true;
  elements.runButton.querySelector("span").textContent = "Running agent workflow…";
  setStatus("Inspecting workspace", "Preparing a clean candidate and asking the local model for a focused patch.", "running", 18);
  try {
    const run = await api("/api/runs", {
      method: "POST",
      body: JSON.stringify({ workspace_path: path, objective, max_attempts: Number(elements.maxAttempts.value) }),
    });
    if (elements.workspacePath.value.trim() === path) {
      elements.workspacePath.value = run.project_path;
      window.localStorage.setItem("codeforge:workspace", run.project_path);
    }
    if (elements.objective.value.trim() === objective) {
      window.localStorage.setItem("codeforge:objective", objective);
    }
    renderRun(run);
    toast(run.status === "ready_for_review" ? "Patch passed validation. Review before applying." : `Run finished: ${run.status}.`);
  } catch (error) {
    setStatus("Could not start run", error.message, "error", 0);
    toast(error.message, true);
  } finally {
    elements.runButton.disabled = false;
    elements.runButton.querySelector("span").textContent = "Generate & validate patch";
  }
}

async function approveRun() {
  if (!activeRun?.id || !activeRun.patch_sha256) return;
  if (
    elements.workspacePath.value.trim() !== activeRun.project_path ||
    elements.objective.value.trim() !== activeRun.objective
  ) {
    return toast("The workspace or task changed after this diff was generated. Start a new run before approving.", true);
  }
  if (!window.confirm("Apply this reviewed patch to your project? CodeForge will create a verified backup first.")) return;
  elements.approveButton.disabled = true;
  try {
    const run = await api(`/api/runs/${activeRun.id}/approve`, {
      method: "POST", body: JSON.stringify({ patch_sha256: activeRun.patch_sha256 }),
    });
    renderRun(run);
    toast("Patch applied. Backup created and approval recorded.");
  } catch (error) {
    elements.approveButton.disabled = false;
    toast(error.message, true);
  }
}

async function rollbackRun() {
  if (!lastApprovedRunId) return;
  if (!window.confirm("Restore the files changed by this run? Rollback is blocked if the workspace has changed since approval.")) return;
  elements.rollbackButton.disabled = true;
  try {
    const run = await api(`/api/runs/${lastApprovedRunId}/rollback`, { method: "POST" });
    renderRun(run);
    toast("Rollback complete. The original workspace fingerprint was restored.");
  } catch (error) {
    elements.rollbackButton.disabled = false;
    toast(error.message, true);
  }
}

elements.validateButton.addEventListener("click", validateWorkspace);
elements.runButton.addEventListener("click", startRun);
elements.approveButton.addEventListener("click", approveRun);
elements.rollbackButton.addEventListener("click", rollbackRun);
function refreshApprovalEligibility() {
  if (activeRun?.status === "ready_for_review") {
    elements.approveButton.disabled =
      elements.workspacePath.value.trim() !== activeRun.project_path ||
      elements.objective.value.trim() !== activeRun.objective;
  }
}

elements.workspacePath.value = window.localStorage.getItem("codeforge:workspace") || "";
elements.objective.value = window.localStorage.getItem("codeforge:objective") || "";
elements.charCount.textContent = `${elements.objective.value.length} / 2000`;
elements.workspacePath.addEventListener("input", () => {
  window.localStorage.setItem("codeforge:workspace", elements.workspacePath.value);
  refreshApprovalEligibility();
});
elements.objective.addEventListener("input", () => {
  elements.charCount.textContent = `${elements.objective.value.length} / 2000`;
  window.localStorage.setItem("codeforge:objective", elements.objective.value);
  refreshApprovalEligibility();
});
elements.copyPatchButton.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(activeRun?.patch || "");
    toast("Diff copied to clipboard.");
  } catch {
    toast("Clipboard access was blocked by the browser.", true);
  }
});

api("/api/health").then(async () => {
  const savedRunId = window.localStorage.getItem("codeforge:last-run");
  if (savedRunId) {
    try {
      renderRun(await api(`/api/runs/${savedRunId}`));
      return;
    } catch {
      window.localStorage.removeItem("codeforge:last-run");
    }
  }
  setStatus("Ready when you are", "Validate a workspace to begin. CodeForge will not apply a patch without your approval.", "idle", 0);
}).catch(() => setStatus("Backend unavailable", "Start CodeForge with `python -m codeforge` and refresh this page.", "error", 0));
