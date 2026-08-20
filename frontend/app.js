const API_BASE = "/api";
const WS_BASE = `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/api`;

let pollingInterval = null;
let activeJobId = null;
let wsConnection = null;

document.addEventListener("DOMContentLoaded", () => {
    // Initial fetch of job history
    fetchJobHistory();

    // Event listener for Refresh Button
    document.getElementById("btn-refresh").addEventListener("click", fetchJobHistory);

    // Event listener for Ingestion Form
    document.getElementById("ingestion-form").addEventListener("submit", handleFormSubmit);
});

// Fetch and Render Job History
async function fetchJobHistory() {
    try {
        const response = await fetch(`${API_BASE}/jobs`);
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        const jobs = await response.ok ? await response.json() : [];
        renderHistoryTable(jobs);
    } catch (error) {
        console.error("Failed to fetch jobs history:", error);
        const tbody = document.getElementById("history-body");
        tbody.innerHTML = `
            <tr>
                <td colspan="5" class="text-center" style="color: var(--accent-red); padding: 20px 0;">
                    Failed to connect to FastAPI backend. Make sure the server is running on port 8000.
                </td>
            </tr>
        `;
    }
}

// Render the Job History table rows
function renderHistoryTable(jobs) {
    const tbody = document.getElementById("history-body");
    if (!jobs || jobs.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="5" class="text-center" style="color: var(--text-secondary); padding: 30px 0;">
                    No extraction jobs found in history.
                </td>
            </tr>
        `;
        return;
    }

    tbody.innerHTML = jobs.map(job => {
        const createdDate = new Date(job.created_at).toLocaleString();
        const slidesCount = job.status_metrics ? job.status_metrics.slides_found : 0;
        
        let actionsHtml = "";
        if (job.status === "completed") {
            actionsHtml = `
                <div class="action-links">
                    <a href="${API_BASE}/jobs/${job.job_id}/downloads?format=pptx" target="_blank" title="Download PowerPoint">PPTX</a>
                    <a href="${API_BASE}/jobs/${job.job_id}/downloads?format=pdf" target="_blank" title="Download PDF">PDF</a>
                    <span style="color: var(--panel-border)">|</span>
                    <button class="btn-delete" onclick="handleDeleteJob('${job.job_id}')">Delete</button>
                </div>
            `;
        } else if (job.status === "running" || job.status === "pending") {
            actionsHtml = `
                <div class="action-links">
                    <span style="color: var(--text-secondary); font-style: italic;">Processing...</span>
                    <span style="color: var(--panel-border)">|</span>
                    <button class="btn-delete" onclick="handleDeleteJob('${job.job_id}')" style="color: var(--accent-red);">Cancel</button>
                </div>
            `;
        } else {
            actionsHtml = `
                <div class="action-links">
                    <button class="btn-delete" onclick="handleDeleteJob('${job.job_id}')">Delete</button>
                </div>
            `;
        }

        return `
            <tr>
                <td><span class="job-id-badge">${job.job_id.substring(0, 8)}...</span></td>
                <td><span class="badge badge-${job.status}">${job.status}</span></td>
                <td><strong>${slidesCount}</strong></td>
                <td style="color: var(--text-secondary); font-size: 0.9rem;">${createdDate}</td>
                <td>${actionsHtml}</td>
            </tr>
        `;
    }).join("");
}

// Handle Form Submission to Start a New Job
async function handleFormSubmit(event) {
    event.preventDefault();

    const videoUrl = document.getElementById("video-url").value.trim();
    const intervalInput = document.getElementById("interval").value;
    const sensitivity = document.getElementById("sensitivity").value;
    const ignoreBottom = parseFloat(document.getElementById("ignore-bottom").value);
    const ignoreTop = parseFloat(document.getElementById("ignore-top").value);
    const persistence = parseInt(document.getElementById("persistence").value);
    const ocr = document.getElementById("ocr").checked;
    const ppt = document.getElementById("ppt").checked;
    const pdf = document.getElementById("pdf").checked;

    const payload = {
        video_path_or_url: videoUrl,
        interval: intervalInput ? parseFloat(intervalInput) : null,
        sensitivity: sensitivity,
        webcam_regions: null,
        ignore_bottom: ignoreBottom,
        ignore_top: ignoreTop,
        persistence_frames: persistence,
        ocr: ocr,
        ppt: ppt,
        pdf: pdf
    };

    const btnSubmit = document.getElementById("btn-submit");
    btnSubmit.disabled = true;
    btnSubmit.innerHTML = `<span class="loading-spinner"></span> Launching Job...`;

    try {
        const response = await fetch(`${API_BASE}/jobs`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });

        if (!response.ok) {
            throw new Error(`Failed to submit job. Status: ${response.status}`);
        }

        const job = await response.json();
        
        // Start tracking
        startTrackingJob(job.job_id);
        fetchJobHistory();

    } catch (error) {
        console.error("Job submission failed:", error);
        alert(`Failed to start job: ${error.message}`);
        btnSubmit.disabled = false;
        btnSubmit.innerHTML = `Start Extraction`;
    }
}

// Start tracking a running job
function startTrackingJob(jobId) {
    if (pollingInterval) {
        clearInterval(pollingInterval);
        pollingInterval = null;
    }
    if (wsConnection) {
        wsConnection.close();
        wsConnection = null;
    }

    activeJobId = jobId;
    document.getElementById("tracker-idle").style.display = "none";
    
    const activePanel = document.getElementById("tracker-active");
    activePanel.style.display = "block";
    
    document.getElementById("active-job-id").innerText = `JOB ID: ${jobId}`;
    updateTrackerUI(0.0, "pending", 0, "--:--:--", "Initializing worker task...");

    // 1. Try WebSocket
    wsConnection = new WebSocket(`${WS_BASE}/jobs/${jobId}/ws`);
    
    wsConnection.onmessage = async (event) => {
        try {
            const status = JSON.parse(event.data);
            handleJobUpdate(jobId, status);
        } catch (err) {
            console.error("Error parsing WS message:", err);
        }
    };
    
    wsConnection.onerror = (error) => {
        console.error("WebSocket error:", error);
    };
    
    wsConnection.onclose = () => {
        console.log("WebSocket connection closed.");
        // If it closes and we haven't hit a terminal state, fallback to polling
        if (activeJobId === jobId && !pollingInterval) {
            console.log("Falling back to HTTP polling...");
            pollingInterval = setInterval(() => pollJobStatus(jobId), 3000);
        }
    };
}

async function handleJobUpdate(jobId, status) {
    let mainStatus = status.status;
    let errorMessage = status.error_message;

    // The first WS payload might lack the global 'status' and 'error_message'
    if (!mainStatus) {
        try {
            const jobResponse = await fetch(`${API_BASE}/jobs/${jobId}`);
            if (jobResponse.ok) {
                const jobDetail = await jobResponse.json();
                mainStatus = jobDetail.status;
                errorMessage = jobDetail.error_message;
            }
        } catch (e) {}
    }
    
    mainStatus = mainStatus || "running";
    
    let speedEtaText = "--:--:--";
    if (status.current_step === 1 && parseFloat(status.speed) > 0) {
        speedEtaText = `${status.eta} / ${status.speed} fps`;
    } else if (parseInt(status.current_step) > 1) {
        speedEtaText = "N/A";
    }

    let displayMessage = "";
    let displayStage = status.current_step_name || "pending";
    
    if (mainStatus === "pending") {
        displayStage = "QUEUED";
        displayMessage = "Waiting for worker allocation...";
    } else if (errorMessage) {
        displayMessage = `Error: ${errorMessage}`;
    } else {
        let stepText = status.current_step > 0 ? `Step ${status.current_step}/4:` : "Initializing:";
        displayMessage = `${stepText} ${status.current_step_name}`;
    }

    updateTrackerUI(
        parseFloat(status.progress) || 0,
        displayStage,
        parseInt(status.slides_found) || 0,
        speedEtaText,
        displayMessage
    );

    // Terminal states
    if (["completed", "failed", "cancelled"].includes(mainStatus)) {
        if (wsConnection) {
            wsConnection.onclose = null; // Prevent fallback polling
            wsConnection.close();
            wsConnection = null;
        }
        if (pollingInterval) {
            clearInterval(pollingInterval);
            pollingInterval = null;
        }
        activeJobId = null;

        if (mainStatus === "completed") {
            document.getElementById("active-stage").innerHTML = `Completed Successfully!`;
            document.getElementById("active-message").innerHTML = `All R2 output links generated. You can now download files from the history list below.`;
        } else if (mainStatus === "failed") {
            document.getElementById("active-stage").innerHTML = `Job Failed`;
            let displayMsg = errorMessage || "An unexpected error occurred during extraction.";
            
            // Map application-level error codes
            if (displayMsg.includes("[AUTH_REQUIRED]")) {
                displayMsg = "<strong>Authentication Required:</strong> This YouTube video requires authenticated access. Configure valid YouTube authentication for the extractor and retry.";
            } else if (displayMsg.includes("[AUTH_EXPIRED]")) {
                displayMsg = "<strong>Authentication Expired:</strong> The configured YouTube authentication is no longer valid. Refresh the authentication and retry.";
            } else if (displayMsg.includes("[AGE_RESTRICTED]")) {
                displayMsg = "<strong>Age Restricted:</strong> This video is age-restricted. Please supply a valid authentication cookie.";
            } else if (displayMsg.includes("[VIDEO_UNAVAILABLE]")) {
                displayMsg = "<strong>Unavailable:</strong> This YouTube video is unavailable or has been removed.";
            } else if (displayMsg.includes("[VIDEO_PRIVATE]")) {
                displayMsg = "<strong>Private Video:</strong> This YouTube video is private and cannot be processed.";
            } else if (displayMsg.includes("[GEO_RESTRICTED]")) {
                displayMsg = "<strong>Geo-Restricted:</strong> This video is not available in the server's region.";
            } else if (displayMsg.includes("[MEMBERS_ONLY]")) {
                displayMsg = "<strong>Members Only:</strong> This is a members-only video. Appropriate authentication is required.";
            } else if (displayMsg.includes("[RATE_LIMITED]")) {
                displayMsg = "<strong>Rate Limited:</strong> YouTube rate limit exceeded. Please try again later.";
            } else if (displayMsg.includes("[BOT_VERIFICATION]")) {
                displayMsg = "<strong>Bot Verification:</strong> YouTube blocked access requiring CAPTCHA/bot verification.";
            }
            
            document.getElementById("active-message").innerHTML = displayMsg;
        } else {
            document.getElementById("active-stage").innerHTML = `Job Cancelled`;
            document.getElementById("active-message").innerHTML = "Task cancelled by user request.";
        }

        // Re-enable form
        const btnSubmit = document.getElementById("btn-submit");
        btnSubmit.disabled = false;
        btnSubmit.innerHTML = `Start Extraction`;
        document.getElementById("ingestion-form").reset();
        
        // Refresh job history automatically
        fetchJobHistory();
    }
}

// Poll job status from API (Fallback mechanism)
async function pollJobStatus(jobId) {
    if (activeJobId !== jobId) return;
    
    try {
        const response = await fetch(`${API_BASE}/jobs/${jobId}/status`);
        if (!response.ok) {
            throw new Error(`Failed to fetch status: ${response.status}`);
        }
        const status = await response.json();
        
        // Feed into the unified update handler
        handleJobUpdate(jobId, status);
    } catch (error) {
        console.error("Polling error:", error);
    }
}

// Update Active Tracker UI fields
function updateTrackerUI(progress, stepName, slides, speedEta, message) {
    document.getElementById("active-stage").innerText = stepName;
    document.getElementById("active-progress-bar").style.width = `${progress}%`;
    document.getElementById("metric-progress").innerText = `${progress.toFixed(1)}%`;
    document.getElementById("metric-slides").innerText = slides;
    document.getElementById("metric-speed-eta").innerText = speedEta;
    document.getElementById("active-message").innerText = message;
}

// Delete or cancel a job
async function handleDeleteJob(jobId) {
    const isCancel = activeJobId === jobId;
    const confirmMsg = isCancel 
        ? "This job is currently active. Are you sure you want to cancel and terminate the execution?"
        : "Are you sure you want to delete this job and all its output files from storage?";
        
    if (!confirm(confirmMsg)) return;

    try {
        const response = await fetch(`${API_BASE}/jobs/${jobId}`, {
            method: "DELETE"
        });

        if (!response.ok) {
            throw new Error(`Failed to delete job: ${response.status}`);
        }

        // If we cancelled the currently tracked job, stop polling
        if (isCancel) {
            clearInterval(pollingInterval);
            pollingInterval = null;
            activeJobId = null;
            
            document.getElementById("tracker-idle").style.display = "block";
            document.getElementById("tracker-active").style.display = "none";
            
            const btnSubmit = document.getElementById("btn-submit");
            btnSubmit.disabled = false;
            btnSubmit.innerHTML = `Start Extraction`;
        }

        fetchJobHistory();
        alert(isCancel ? "Job cancellation triggered." : "Job deleted successfully.");

    } catch (error) {
        console.error("Delete operation failed:", error);
        alert(`Failed to delete job: ${error.message}`);
    }
}
