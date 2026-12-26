const API_BASE = "http://localhost:8000";

let activeWebSocket = null;
let activeJobId = null;
let currentClassId = null;

document.addEventListener("DOMContentLoaded", () => {
    // Generate a unique session ID for this browser tab instance
    if (!currentClassId) {
        currentClassId = crypto.randomUUID();
    }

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
        const url = currentClassId ? `${API_BASE}/jobs?class_id=${currentClassId}` : `${API_BASE}/jobs`;
        const response = await fetch(url);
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

    // Use the auto-generated session ID
    const classId = currentClassId;

    const videoUrl = document.getElementById("video-url").value.trim();
    const intervalInput = null;
    const sensitivity = "medium";
    const ignoreBottom = 0.08;
    const ignoreTop = 0.0;
    const persistence = parseInt(document.getElementById("persistence").value);
    const ocr = document.getElementById("ocr").checked;
    const ppt = document.getElementById("ppt").checked;
    const pdf = document.getElementById("pdf").checked;

    const payload = {
        class_id: classId,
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
    btnSubmit.classList.add("launching");
    btnSubmit.innerHTML = `<span class="rocket">🚀</span> Launching...`;

    // Trigger Cosmos Background Zoom
    const cosmosBg = document.getElementById("cosmos-bg");
    if (cosmosBg) {
        cosmosBg.classList.add("zoomed");
    }

    // Spawn Flying Rocket
    const flyingRocket = document.createElement("div");
    flyingRocket.className = "flying-rocket";
    flyingRocket.innerText = "🚀";
    document.body.appendChild(flyingRocket);
    
    // Clean up flying rocket after animation completes
    setTimeout(() => {
        if (flyingRocket.parentNode) {
            flyingRocket.parentNode.removeChild(flyingRocket);
        }
    }, 3500);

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
        btnSubmit.classList.remove("launching");
        btnSubmit.innerHTML = `<span class="rocket">🚀</span> Start Extraction`;
        
        // Reset Cosmos Background Zoom
        const cosmosBg = document.getElementById("cosmos-bg");
        if (cosmosBg) {
            cosmosBg.classList.remove("zoomed");
        }
    }
}

// Start tracking a running job using WebSockets
let pollInterval = null;

// Start tracking a running job using WebSockets + REST Polling fallback
function startTrackingJob(jobId) {
    if (activeWebSocket) {
        activeWebSocket.close();
        activeWebSocket = null;
    }
    if (pollInterval) {
        clearInterval(pollInterval);
        pollInterval = null;
    }

    activeJobId = jobId;
    document.getElementById("tracker-idle").style.display = "none";
    
    const activePanel = document.getElementById("tracker-active");
    activePanel.style.display = "block";
    
    document.getElementById("active-job-id").innerText = `JOB ID: ${jobId}`;
    updateTrackerUI(0.0, "pending", 0, "--:--:--", "Initializing worker task...");

    // Connect WebSocket
    const wsProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${wsProtocol}//localhost:8000/jobs/${jobId}/ws`;
    try {
        activeWebSocket = new WebSocket(wsUrl);

        activeWebSocket.onmessage = function(event) {
            try {
                const data = JSON.parse(event.data);
                if (data.job_id && data.job_id !== activeJobId) return;
                handleWebSocketMessage(data);
            } catch (e) {
                console.error("Error parsing WS message", e);
            }
        };

        activeWebSocket.onclose = function() {
            console.log("WebSocket connection closed.");
        };
    } catch (e) {
        console.warn("WebSocket initialization failed, relying on REST polling:", e);
    }

    // Poll status via REST fallback every 2 seconds
    const pollStatus = async () => {
        try {
            const res = await fetch(`${API_BASE}/jobs/${jobId}/status`);
            if (res.ok) {
                const status = await res.json();
                handleWebSocketMessage(status);
            }
        } catch (e) {
            console.error("Poll status error:", e);
        }
    };
    pollStatus();
    pollInterval = setInterval(pollStatus, 2000);
}

// Handle incoming websocket data or polling updates
function handleWebSocketMessage(status) {
    try {
        // Ensure data types
        status.progress = parseFloat(status.progress) || 0.0;
        status.current_step = parseInt(status.current_step) || 0;
        status.slides_found = parseInt(status.slides_found) || 0;
        status.speed = parseFloat(status.speed) || 0.0;
        
        const mainStatus = status.status || "running";
        
        let speedEtaText = "--:--:--";
        if (status.current_step === 1 && status.speed > 0) {
            speedEtaText = `${status.eta} / ${status.speed} fps`;
        } else if (status.current_step > 1) {
            speedEtaText = "N/A";
        }

        updateTrackerUI(
            status.progress,
            status.current_step_name,
            status.slides_found,
            speedEtaText,
            status.error_message ? `Error: ${status.error_message}` : `Step ${status.current_step}/4: ${status.current_step_name}`
        );

        // Terminal states
        if (["completed", "failed", "cancelled"].includes(mainStatus)) {
            if (activeWebSocket) {
                activeWebSocket.close();
                activeWebSocket = null;
            }
            if (pollInterval) {
                clearInterval(pollInterval);
                pollInterval = null;
            }
            fetchJobHistory();
        }
    } catch (e) {
        console.error("Error handling status update:", e);
    }
}
            activeJobId = null;

            if (mainStatus === "completed") {
                document.getElementById("active-stage").innerHTML = `Completed Successfully!`;
                document.getElementById("active-message").innerHTML = `All R2 output links generated. You can now download files from the history list below.`;
            } else if (mainStatus === "failed") {
                document.getElementById("active-stage").innerHTML = `Job Failed`;
                let displayMsg = status.error_message || "An unexpected error occurred during extraction.";
                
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
            btnSubmit.classList.remove("launching");
            btnSubmit.innerHTML = `<span class="rocket">🚀</span> Start Extraction`;
            document.getElementById("ingestion-form").reset();
            
            // Reset Cosmos Background Zoom
            const cosmosBg = document.getElementById("cosmos-bg");
            if (cosmosBg) {
                cosmosBg.classList.remove("zoomed");
            }

            // Refresh history list
            fetchJobHistory();
        }

    } catch (error) {
        console.error("Error processing job status message:", error);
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
            if (activeWebSocket) {
                activeWebSocket.close();
                activeWebSocket = null;
            }
            activeJobId = null;
            
            document.getElementById("tracker-idle").style.display = "block";
            document.getElementById("tracker-active").style.display = "none";
            
            const btnSubmit = document.getElementById("btn-submit");
            btnSubmit.disabled = false;
            btnSubmit.classList.remove("launching");
            btnSubmit.innerHTML = `<span class="rocket">🚀</span> Start Extraction`;
            
            // Reset Cosmos Background Zoom
            const cosmosBg = document.getElementById("cosmos-bg");
            if (cosmosBg) {
                cosmosBg.classList.remove("zoomed");
            }
        }

        fetchJobHistory();
        alert(isCancel ? "Job cancellation triggered." : "Job deleted successfully.");

    } catch (error) {
        console.error("Delete operation failed:", error);
        alert(`Failed to delete job: ${error.message}`);
    }
}
