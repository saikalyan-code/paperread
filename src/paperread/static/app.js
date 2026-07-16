const form = document.getElementById("upload-form");
const fileInput = document.getElementById("pdf-file");
const submitBtn = document.getElementById("submit-btn");
const statusCard = document.getElementById("status-card");
const reportCard = document.getElementById("report-card");
const paperIdEl = document.getElementById("paper-id");
const jobIdEl = document.getElementById("job-id");
const jobStatusEl = document.getElementById("job-status");
const progressList = document.getElementById("progress-list");
const errorMsg = document.getElementById("error-msg");
const reportContent = document.getElementById("report-content");
const downloadBtn = document.getElementById("download-md");

let currentMarkdown = "";

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const file = fileInput.files[0];
  if (!file) return;

  submitBtn.disabled = true;
  reportCard.classList.add("hidden");
  statusCard.classList.remove("hidden");
  errorMsg.classList.add("hidden");
  progressList.innerHTML = "";
  reportContent.innerHTML = "";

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
  }
});

async function pollJob(jobId, paperId) {
  const maxAttempts = 120;

  for (let i = 0; i < maxAttempts; i++) {
    const res = await fetch(`/jobs/${jobId}`);
    if (!res.ok) throw new Error("Failed to fetch job status");

    const job = await res.json();
    updateStatus(job);

    if (job.status === "completed") {
      await loadReport(paperId);
      return;
    }
    if (job.status === "failed") {
      showError(job.error || "Analysis failed");
      return;
    }

    await sleep(2000);
  }

  showError("Timed out waiting for analysis to complete.");
}

function updateStatus(job) {
  jobStatusEl.textContent = job.status;
  jobStatusEl.className = `badge ${job.status}`;

  progressList.innerHTML = "";
  const progress = job.progress || {};
  for (const [key, value] of Object.entries(progress)) {
    const li = document.createElement("li");
    li.textContent = `${key}: ${value}`;
    progressList.appendChild(li);
  }
}

async function loadReport(paperId) {
  const res = await fetch(`/papers/${paperId}/report?format=markdown`);
  if (!res.ok) throw new Error("Report not found");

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
