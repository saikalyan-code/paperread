const form = document.getElementById("upload-form");
const fileInput = document.getElementById("pdf-file");
const fileLabel = document.getElementById("file-label");
const dropzone = document.getElementById("dropzone");
const submitBtn = document.getElementById("submit-btn");
const stopBtn = document.getElementById("stop-btn");
const statusCard = document.getElementById("status-card");
const reportCard = document.getElementById("report-card");
const paperIdEl = document.getElementById("paper-id");
const jobIdEl = document.getElementById("job-id");
const jobStatusEl = document.getElementById("job-status");
const progressWrap = document.getElementById("progress-wrap");
const progressBar = document.getElementById("progress-bar");
const progressFill = document.getElementById("progress-fill");
const progressLabel = document.getElementById("progress-label");

const SECTION_STEPS = "abcdefghij".split("");
const PROGRESS_ORDER = ["ingestion", "staging", "section_index", ...SECTION_STEPS, "compile"];

function orderedProgressSteps(progress) {
  return PROGRESS_ORDER.filter((s) => s in progress);
}
const errorMsg = document.getElementById("error-msg");
const reportContent = document.getElementById("report-content");
const downloadBtn = document.getElementById("download-md");

let currentMarkdown = "";
let completedSectionCount = 0;

function setSelectedFile(file) {
  if (!file) {
    fileLabel.textContent = "No file selected";
    return;
  }
  fileLabel.textContent = file.name;
}

fileInput.addEventListener("change", () => {
  setSelectedFile(fileInput.files[0]);
});

["dragenter", "dragover"].forEach((ev) => {
  dropzone.addEventListener(ev, (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
});

["dragleave", "drop"].forEach((ev) => {
  dropzone.addEventListener(ev, (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
  });
});

dropzone.addEventListener("drop", (e) => {
  const file = e.dataTransfer?.files?.[0];
  if (!file || !file.name.toLowerCase().endsWith(".pdf")) return;
  const dt = new DataTransfer();
  dt.items.add(file);
  fileInput.files = dt.files;
  setSelectedFile(file);
});

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const file = fileInput.files[0];
  if (!file) return;

  submitBtn.disabled = true;
  stopBtn.disabled = false;
  reportCard.classList.remove("hidden");
  statusCard.classList.remove("hidden");
  errorMsg.classList.add("hidden");
  setProgressBar(0);
  progressWrap.hidden = false;
  reportContent.innerHTML = "<p class=\"muted\">Sections appear here as they complete…</p>";
  completedSectionCount = 0;
  currentMarkdown = "";

  try {
    const body = new FormData();
    body.append("file", file);

    const res = await fetch("/papers/upload", { method: "POST", body });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Upload failed");
    }

    const { job_id, paper_id } = await res.json();
    paperIdEl.textContent = paper_id;
    jobIdEl.textContent = job_id;

    await pollJob(job_id, paper_id);
  } catch (err) {
    showError(err.message);
  } finally {
    submitBtn.disabled = false;
    stopBtn.disabled = true;
  }
});

stopBtn.addEventListener("click", async () => {
  const jobId = jobIdEl.textContent;
  if (!jobId || jobId === "—") return;
  stopBtn.disabled = true;
  try {
    await fetch(`/jobs/${jobId}/cancel`, { method: "POST" });
  } catch (_) {
    stopBtn.disabled = false;
  }
});

async function pollJob(jobId, paperId) {
  const terminal = new Set(["completed", "failed", "cancelled"]);
  const started = Date.now();

  while (true) {
    const res = await fetch(`/jobs/${jobId}`);
    if (!res.ok) throw new Error("Failed to fetch job status");

    const job = await res.json();
    updateStatus(job, started);
    await refreshReportIfNewSections(job, paperId);

    if (terminal.has(job.status)) {
      if (job.status === "failed") {
        await loadReport(paperId);
        showError(job.error || "Analysis failed");
        return;
      }
      await loadReport(paperId);
      return;
    }

    await sleep(2000);
  }
}

async function refreshReportIfNewSections(job, paperId) {
  const progress = job.progress || {};
  const done = Object.entries(progress).filter(
    ([key, value]) => /^[a-j]$/.test(key) && value === "completed"
  ).length;
  if (done <= completedSectionCount) return;
  completedSectionCount = done;
  await loadReport(paperId, false);
}

function progressPercent(progress, jobStatus) {
  if (jobStatus === "completed") return 100;
  const steps = orderedProgressSteps(progress);
  if (!steps.length) return jobStatus === "completed" ? 100 : 0;
  let completed = 0;
  let running = false;
  for (const step of steps) {
    const state = progress[step];
    if (state === "completed") completed += 1;
    else if (state === "running") running = true;
  }
  const fraction = (completed + (running ? 0.5 : 0)) / steps.length;
  return Math.min(100, Math.round(fraction * 100));
}

function setProgressBar(percent) {
  progressFill.style.width = `${percent}%`;
  progressBar.setAttribute("aria-valuenow", String(percent));
  progressLabel.textContent = `${percent}%`;
}

function updateStatus(job, startedAt = Date.now()) {
  const elapsedMin = Math.floor((Date.now() - startedAt) / 60000);
  jobStatusEl.textContent = `${job.status} · ${elapsedMin}m`;
  jobStatusEl.className = `badge ${job.status}`;

  const progress = job.progress || {};
  setProgressBar(progressPercent(progress, job.status));
  progressWrap.hidden = false;
}

async function loadReport(paperId, required = true) {
  const res = await fetch(`/papers/${paperId}/report?format=markdown`);
  if (!res.ok) {
    if (required) throw new Error("Report not found");
    return;
  }

  const data = await res.json();
  currentMarkdown = data.content;
  reportContent.innerHTML = marked.parse(currentMarkdown);
  reportCard.classList.remove("hidden");
}

downloadBtn.addEventListener("click", () => {
  if (!currentMarkdown) return;
  const blob = new Blob([currentMarkdown], { type: "text/markdown" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `paperread-report-${paperIdEl.textContent}.md`;
  a.click();
  URL.revokeObjectURL(url);
});

function showError(message) {
  errorMsg.textContent = message;
  errorMsg.classList.remove("hidden");
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
