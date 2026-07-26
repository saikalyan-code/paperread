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
const PROGRESS_ORDER = ["ingestion", "section_summaries", "staging", "section_index", ...SECTION_STEPS, "compile"];

function orderedProgressSteps(progress) {
  return PROGRESS_ORDER.filter((s) => s in progress);
}
const errorMsg = document.getElementById("error-msg");
const reportContent = document.getElementById("report-content");
const downloadBtn = document.getElementById("download-md");

let currentMarkdown = "";
let completedSectionCount = 0;
let lastSummaryDone = 0;
let ingestionSectionsLoaded = false;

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
  reportContent.innerHTML = "<p class=\"muted\">Section summaries will appear here as they are generated.</p>";
  completedSectionCount = 0;
  lastSummaryDone = 0;
  ingestionSectionsLoaded = false;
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
    const prog = job.progress || {};
    if (prog.ingestion === "completed" && !ingestionSectionsLoaded) {
      ingestionSectionsLoaded = true;
      await loadPdfSections(paperId, false);
    }
    const summaryDone = parseInt(prog.summary_done || "0", 10);
    if (summaryDone > lastSummaryDone) {
      lastSummaryDone = summaryDone;
      await loadPdfSections(paperId, false);
      const rep = await fetch(`/papers/${paperId}/report?format=markdown`);
      if (rep.ok) {
        const data = await rep.json();
        currentMarkdown = data.content;
      }
    }
    await refreshReportIfNewSections(job, paperId);

    if (terminal.has(job.status)) {
      if (job.status === "failed") {
        await loadPdfSections(paperId, false);
        await loadReport(paperId, false);
        showError(job.error || "Analysis failed");
        return;
      }
      await loadPdfSections(paperId);
      const rep = await fetch(`/papers/${paperId}/report?format=markdown`);
      if (rep.ok) {
        const data = await rep.json();
        currentMarkdown = data.content;
      }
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

const PROGRESS_META_KEYS = new Set(["summary_total", "summary_done"]);

function progressPercent(progress, jobStatus) {
  if (jobStatus === "completed") return 100;
  const steps = orderedProgressSteps(progress).filter((s) => !PROGRESS_META_KEYS.has(s));
  if (!steps.length) return 0;
  let completed = 0;
  for (const step of steps) {
    const state = progress[step];
    if (state === "completed") {
      completed += 1;
      continue;
    }
    if (state === "running") {
      if (step === "section_summaries") {
        const total = parseInt(progress.summary_total || "0", 10);
        const done = parseInt(progress.summary_done || "0", 10);
        completed += total > 0 ? done / total : 0.5;
      } else {
        completed += 0.5;
      }
      break;
    }
    break;
  }
  return Math.min(100, Math.round((completed / steps.length) * 100));
}

function setProgressBar(percent, progress = {}) {
  progressFill.style.width = `${percent}%`;
  progressBar.setAttribute("aria-valuenow", String(percent));
  const total = parseInt(progress.summary_total || "0", 10);
  const done = parseInt(progress.summary_done || "0", 10);
  if (progress.section_summaries === "running" && total > 0) {
    progressLabel.textContent = `${percent}% · ${done}/${total} sections`;
  } else {
    progressLabel.textContent = `${percent}%`;
  }
}

function updateStatus(job, startedAt = Date.now()) {
  const elapsedMin = Math.floor((Date.now() - startedAt) / 60000);
  jobStatusEl.textContent = `${job.status} · ${elapsedMin}m`;
  jobStatusEl.className = `badge ${job.status}`;

  const progress = job.progress || {};
  setProgressBar(progressPercent(progress, job.status), progress);
  progressWrap.hidden = false;
}

function renderReadingNote(note) {
  if (!note || !note.details_paragraph) return "";
  const op = note.opinion || {};
  let similar = "";
  if (op.similar_work && op.similar_work.length) {
    similar = op.similar_work
      .slice(0, 3)
      .map(
        (l) =>
          `<li><a href="${escapeHtml(l.url)}" target="_blank" rel="noopener">${escapeHtml(l.title)}</a></li>`
      )
      .join("");
    similar = `<p class="note-label">Similar work (web)</p><ul class="note-links">${similar}</ul>`;
  } else if (op.research_gap_comment) {
    similar = `<p class="note-label">Similar work (web)</p><p class="muted">None identified.</p>`;
  }
  const gap = op.research_gap_comment
    ? `<p class="note-label">Research gap</p><p>${escapeHtml(op.research_gap_comment)}</p>`
    : "";
  const fut = op.future_scope_comment
    ? `<p class="note-label">Future scope</p><p>${escapeHtml(op.future_scope_comment)}</p>`
    : "";
  return `<section class="reading-note">
    <h3 class="note-heading">NOTE</h3>
    <p class="note-details">${escapeHtml(note.details_paragraph)}</p>
    <h4 class="note-sub">Opinion</h4>
    ${gap}${similar}${fut}
  </section>`;
}

async function loadPdfSections(paperId, required = true) {
  const res = await fetch(`/papers/${paperId}/sections`);
  if (!res.ok) {
    if (required) throw new Error("PDF sections not found");
    return;
  }

  const data = await res.json();
  const overviewHtml = (data.overview_figures || [])
    .map(
      (f) => `<figure class="overview-figure">
        <img src="/papers/${paperId}/assets/${encodeURIComponent(f.filename)}" alt="" loading="lazy" />
        <figcaption>${escapeHtml(f.caption || f.filename)}</figcaption>
      </figure>`
    )
    .join("");
  const overviewBlock = overviewHtml
    ? `<div class="overview-figures"><h3 class="overview-heading">Overview figures</h3>${overviewHtml}</div>`
    : "";

  const list = data.sections.some((s) => s.summary)
    ? data.sections.filter((s) => s.summary)
    : data.sections;
  const blocks = list
    .map((s) => {
      const summaryBlock = s.summary
        ? `<p class="section-summary">${escapeHtml(s.summary)}</p>`
        : `<p class="section-summary muted">Summary pending…</p>`;
      return `<article class="section-block">
        <h3 class="section-heading">${escapeHtml(s.title)}</h3>
        ${summaryBlock}
      </article>`;
    })
    .join("");

  const noteBlock = renderReadingNote(data.reading_note);
  const title = data.title ? `<p class="muted doc-title">${escapeHtml(data.title)}</p>` : "";
  reportContent.innerHTML = `${title}${overviewBlock}<p class="sections-count"><strong>${list.length}</strong> sections${data.sections.some((s) => s.summary) ? " summarized" : ""}</p>
    <div class="section-list">${blocks}</div>${noteBlock}`;
  reportCard.classList.remove("hidden");
  document.getElementById("report-panel-title").textContent = "Section summaries";
  const dl = document.getElementById("download-md");
  if (dl) dl.classList.remove("hidden");
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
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
  document.getElementById("report-panel-title").textContent = "Report";
  document.getElementById("download-md").classList.remove("hidden");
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
