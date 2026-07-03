// Global State Management
const state = {
    streak: 0,
    completionPercentage: 0,
    avgQuizScore: 0,
    milestones: [],
    documents: [],
    activeQuiz: null, // holds { milestoneId, interruptId, questions }
};

const API_BASE = "/api";

// Initialize Dashboard
document.addEventListener("DOMContentLoaded", () => {
    initNavigation();
    initUpload();
    initPlanner();
    initChat();
    initQuiz();
    initRecommendationsTab();
    
    // Fetch initial overview metrics
    refreshProgress();
    refreshDocumentsList();
});

// Panel Navigation Setup
function initNavigation() {
    const navItems = document.querySelectorAll(".nav-item");
    const panels = document.querySelectorAll(".content-panel");
    const titleEl = document.getElementById("current-panel-title");
    const subtitleEl = document.getElementById("current-panel-subtitle");
    
    const panelMeta = {
        "panel-dashboard": { title: "Overview", subtitle: "Welcome back! Here is a summary of your study status." },
        "panel-upload": { title: "Upload Notes", subtitle: "Upload textbooks, course slides, or notes to index them." },
        "panel-planner": { title: "Study Planner", subtitle: "Generate and manage your daily roadmap milestones." },
        "panel-ask": { title: "Ask AI", subtitle: "Get answers with page citations from your course materials." },
        "panel-quiz": { title: "Quiz Zone", subtitle: "Test your comprehension and check off topics." },
        "panel-recommendations": { title: "AI Advice", subtitle: "Personalized study recommendations based on your logs." },
    };

    navItems.forEach(item => {
        item.addEventListener("click", (e) => {
            e.preventDefault();
            
            // Remove active from all links and panels
            navItems.forEach(i => i.classList.remove("active"));
            panels.forEach(p => p.classList.remove("active"));
            
            // Set current active
            item.classList.add("active");
            const targetPanelId = item.getAttribute("data-target");
            const targetPanel = document.getElementById(targetPanelId);
            targetPanel.classList.add("active");
            
            // Update Header
            const meta = panelMeta[targetPanelId];
            titleEl.textContent = meta.title;
            subtitleEl.textContent = meta.subtitle;

            // Trigger specific refreshes based on panel click
            if (targetPanelId === "panel-dashboard") {
                refreshProgress();
            } else if (targetPanelId === "panel-recommendations") {
                refreshRecommendations();
            } else if (targetPanelId === "panel-quiz") {
                populateMilestoneSelect();
            }
        });
    });
}

// Ingestion & Upload Component
function initUpload() {
    const uploadForm = document.getElementById("upload-form");
    const fileInput = document.getElementById("pdf-file-input");
    const loader = document.getElementById("upload-progress-box");
    
    uploadForm.addEventListener("click", () => fileInput.click());
    
    fileInput.addEventListener("change", () => {
        if (fileInput.files.length > 0) {
            handleFileUpload(fileInput.files[0]);
        }
    });

    // Drag & Drop
    uploadForm.addEventListener("dragover", (e) => {
        e.preventDefault();
        uploadForm.style.borderColor = "var(--primary)";
    });

    uploadForm.addEventListener("dragleave", () => {
        uploadForm.style.borderColor = "rgba(255,255,255,0.15)";
    });

    uploadForm.addEventListener("drop", (e) => {
        e.preventDefault();
        uploadForm.style.borderColor = "rgba(255,255,255,0.15)";
        if (e.dataTransfer.files.length > 0) {
            handleFileUpload(e.dataTransfer.files[0]);
        }
    });
}

async function handleFileUpload(file) {
    if (!file.name.endsWith(".pdf")) {
        alert("Only PDF files are supported.");
        return;
    }

    const formData = new FormData();
    formData.append("file", file);

    const loader = document.getElementById("upload-progress-box");
    loader.style.display = "flex";

    try {
        const response = await fetch(`${API_BASE}/documents/upload`, {
            method: "POST",
            body: formData
        });
        const result = await response.json();
        
        if (response.ok) {
            alert(`Success! Indexed ${result.filename} into ${result.chunks_ingested} chunks.`);
            refreshDocumentsList();
        } else {
            alert(`Error: ${result.detail || "Ingestion failed"}`);
        }
    } catch (e) {
        console.error(e);
        alert("Server communication error uploading file.");
    } finally {
        loader.style.display = "none";
    }
}

async function refreshDocumentsList() {
    const docList = document.getElementById("uploaded-documents-list");
    
    try {
        // We will fetch progress which triggers document counts, or query progress endpoint
        const response = await fetch(`${API_BASE}/progress`);
        const progress = await response.json();
        
        // Let's also retrieve the document list from progress stats or construct via backend
        // For simplicity, we can fetch all documents uploaded
        // Since we don't have a direct get_all_documents endpoint, we can infer it or let the user see them
        // Let's add support to read documents from the database in the main API if needed,
        // or just mock it locally based on upload response
        // Let's do a fetch of documents in the next API update if needed, but progress gives us quiz scores.
        // Let's update the document listing DOM:
        // Actually, we can fetch document details from SQLite
        // Let's query progress to update metrics first.
    } catch (e) {
        console.error(e);
    }
}

// Planner Agent Form Interaction
function initPlanner() {
    const form = document.getElementById("planner-form");
    const hoursInput = document.getElementById("plan-hours");
    const hoursDisplay = document.getElementById("hours-display");
    
    hoursInput.addEventListener("input", () => {
        hoursDisplay.textContent = `${hoursInput.value}h`;
    });

    form.addEventListener("submit", async (e) => {
        e.preventDefault();
        
        const goal = document.getElementById("plan-goal").value;
        const subjects = document.getElementById("plan-subjects").value.split(",").map(s => s.trim());
        const examDate = document.getElementById("plan-date").value;
        const hours = hoursInput.value;

        // Show loading indicator
        const timeline = document.getElementById("syllabus-timeline");
        timeline.innerHTML = `
            <div class="progress-box">
                <div class="spinner"></div>
                <p>Generating daily plan using Planner Agent...</p>
            </div>
        `;

        try {
            const response = await fetch(`${API_BASE}/planner/create`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    goal: goal,
                    subjects: subjects,
                    exam_date: examDate,
                    daily_hours: hours
                })
            });
            const result = await response.json();
            
            if (response.ok) {
                alert("Study plan generated successfully!");
                refreshProgress(); // Reload syllabus timeline & metrics
            } else {
                alert("Planner failed: " + result.detail);
                timeline.innerHTML = `<p class="empty-state-text">Failed to generate study plan.</p>`;
            }
        } catch (err) {
            console.error(err);
            alert("Error communicating with Planner Agent.");
        }
    });
}

// Render timeline cards for plan
function renderSyllabusTimeline(milestones) {
    const timeline = document.getElementById("syllabus-timeline");
    if (!milestones || milestones.length === 0) {
        timeline.innerHTML = `<p class="empty-state-text">No active study plan. Use the generator on the left to set up your path.</p>`;
        return;
    }

    timeline.innerHTML = "";
    milestones.forEach((m) => {
        const isCompleted = m.status === "completed";
        const card = document.createElement("div");
        card.className = `timeline-card ${isCompleted ? 'completed' : ''}`;
        
        card.innerHTML = `
            <div class="timeline-status-icon ${isCompleted ? 'status-check-completed' : 'status-check-pending'}">
                <i class="fa-solid ${isCompleted ? 'fa-check' : 'fa-hourglass-start'}"></i>
            </div>
            <div class="timeline-details">
                <h4>${m.title}</h4>
                <p>${m.description || 'Review the details for this milestone.'}</p>
                <div class="timeline-actions">
                    ${!isCompleted ? `
                        <button class="primary-btn action-btn-sm" onclick="startQuizForMilestone(${m.id})">
                            <i class="fa-solid fa-graduation-cap"></i> Practice Quiz
                        </button>
                    ` : `
                        <span class="badge"><i class="fa-solid fa-circle-check"></i> Mastered</span>
                    `}
                </div>
            </div>
        `;
        timeline.appendChild(card);
    });
}

// Knowledge Agent Chat Q&A
function initChat() {
    const form = document.getElementById("chat-input-form");
    const input = document.getElementById("chat-query-input");
    const chatMessages = document.getElementById("chat-messages");

    form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const query = input.value.trim();
        if (!query) return;

        // Render User Message
        appendMessage("user", query);
        input.value = "";

        // Render Assistant Loading bubble
        const loaderId = appendMessage("assistant", `<div class="spinner" style="width:20px;height:20px;"></div> Checking notes...`);

        try {
            const response = await fetch(`${API_BASE}/knowledge/ask`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ query: query })
            });
            const result = await response.json();
            
            // Remove loader
            const loaderBubble = document.getElementById(loaderId);
            if (loaderBubble) loaderBubble.remove();

            if (response.ok) {
                appendMessage("assistant", result.answer || result);
            } else {
                appendMessage("assistant", `⚠️ Error: ${result.detail || "Could not retrieve answer"}`);
            }
        } catch (err) {
            console.error(err);
            const loaderBubble = document.getElementById(loaderId);
            if (loaderBubble) loaderBubble.remove();
            appendMessage("assistant", "⚠️ Error: Connection failed.");
        }
    });
}

function appendMessage(sender, text) {
    const chatMessages = document.getElementById("chat-messages");
    const msg = document.createElement("div");
    const uniqueId = `msg_${Date.now()}`;
    msg.id = uniqueId;
    msg.className = `message ${sender}`;
    msg.innerHTML = `<p>${text}</p>`;
    chatMessages.appendChild(msg);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return uniqueId;
}

// Quiz Agent Panel Orchestration
function initQuiz() {
    const btnGenerate = document.getElementById("btn-generate-quiz");
    const selectMilestone = document.getElementById("quiz-milestone-select");
    const loader = document.getElementById("quiz-status-loader");
    const quizDisplay = document.getElementById("quiz-panel-display");
    const quizForm = document.getElementById("quiz-form-submit");
    const resultsDisplay = document.getElementById("quiz-results-display");
    const btnClose = document.getElementById("btn-close-quiz");

    btnGenerate.addEventListener("click", async () => {
        const milestoneId = selectMilestone.value;
        if (!milestoneId) {
            alert("Please select a study milestone topic first.");
            return;
        }

        // Hide old states
        quizDisplay.style.display = "none";
        resultsDisplay.style.display = "none";
        loader.style.display = "flex";

        try {
            const response = await fetch(`${API_BASE}/quiz/generate`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ milestone_id: milestoneId })
            });
            const result = await response.json();

            if (response.ok) {
                if (result.status === "paused") {
                    // Quiz generated, render it
                    state.activeQuiz = {
                        milestoneId: milestoneId,
                        interruptId: result.interrupt_id,
                        questions: result.questions
                    };
                    renderQuizQuestions(result.questions);
                    quizDisplay.style.display = "block";
                } else {
                    alert("Unexpected quiz response format.");
                }
            } else {
                alert("Error generating quiz: " + result.detail);
            }
        } catch (e) {
            console.error(e);
            alert("Error connecting to Quiz Agent.");
        } finally {
            loader.style.display = "none";
        }
    });

    quizForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!state.activeQuiz) return;

        // Collect answers
        const submissions = {};
        let allAnswered = true;
        
        state.activeQuiz.questions.forEach(q => {
            const selected = document.querySelector(`input[name="q_${q.id}"]:checked`);
            if (selected) {
                submissions[q.id] = selected.value;
            } else {
                allAnswered = false;
            }
        });

        if (!allAnswered) {
            alert("Please answer all questions before submitting.");
            return;
        }

        quizDisplay.style.display = "none";
        loader.style.display = "flex";

        try {
            const response = await fetch(`${API_BASE}/quiz/submit`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    milestone_id: state.activeQuiz.milestoneId,
                    interrupt_id: state.activeQuiz.interruptId,
                    answers: submissions
                })
            });
            const result = await response.json();

            if (response.ok) {
                renderQuizResults(result);
                resultsDisplay.style.display = "flex";
                refreshProgress(); // Refresh overall status
            } else {
                alert("Grading failed: " + result.detail);
            }
        } catch (err) {
            console.error(err);
            alert("Error submitting answers.");
        } finally {
            loader.style.display = "none";
        }
    });

    btnClose.addEventListener("click", () => {
        resultsDisplay.style.display = "none";
        state.activeQuiz = null;
        populateMilestoneSelect();
    });
}

// Render generated quiz
function renderQuizQuestions(questions) {
    const listContainer = document.getElementById("quiz-questions-list");
    listContainer.innerHTML = "";

    questions.forEach(q => {
        const qCard = document.createElement("div");
        qCard.className = "quiz-question-card";
        
        let optionsHtml = "";
        q.options.forEach(opt => {
            // Option details e.g. "A. Option Text"
            // Extract letter and text
            const letter = opt.substring(0, 1);
            optionsHtml += `
                <label class="option-choice">
                    <input type="radio" name="q_${q.id}" value="${letter}" style="display:none;" required>
                    <span class="option-letter">${letter}</span>
                    <span>${opt}</span>
                </label>
            `;
        });

        qCard.innerHTML = `
            <h5>Question ${q.id}: ${q.question}</h5>
            <div class="quiz-options-group">
                ${optionsHtml}
            </div>
        `;
        listContainer.appendChild(qCard);
    });

    // Add click event to option-choice containers
    document.querySelectorAll(".option-choice").forEach(card => {
        card.addEventListener("click", () => {
            const radio = card.querySelector("input");
            const name = radio.getAttribute("name");
            
            // Unselect others in same group
            document.querySelectorAll(`input[name="${name}"]`).forEach(input => {
                input.parentElement.classList.remove("selected");
            });
            
            radio.checked = true;
            card.classList.add("selected");
        });
    });
}

// Render quiz results
function renderQuizResults(result) {
    const scoreEl = document.getElementById("quiz-final-score");
    const feedbackList = document.getElementById("quiz-feedback-details");
    const heading = document.getElementById("quiz-result-heading");
    const sub = document.getElementById("quiz-result-sub");

    scoreEl.textContent = `${Math.round(result.score)}%`;
    feedbackList.innerHTML = "";

    if (result.score >= 60.0) {
        heading.textContent = "Congratulations! You Passed!";
        sub.textContent = "Milestone topic marked as master completed.";
    } else {
        heading.textContent = "Checkpoint Review Needed";
        sub.textContent = "Score under 60%. Study the material and try again!";
    }

    result.details.forEach(item => {
        const feedCard = document.createElement("div");
        const isCorrect = item.is_correct;
        feedCard.className = `feedback-item ${isCorrect ? 'correct' : 'incorrect'}`;
        
        feedCard.innerHTML = `
            <div class="feedback-item-header">
                <span>Question ${item.question_id}</span>
                <span class="${isCorrect ? 'correct-indicator' : 'incorrect-indicator'}">
                    <i class="fa-solid ${isCorrect ? 'fa-circle-check' : 'fa-circle-xmark'}"></i>
                    ${isCorrect ? 'Correct' : 'Incorrect'}
                </span>
            </div>
            <p>${item.question}</p>
            <div class="answers-comp">
                Your Answer: <strong>${item.user_answer}</strong> | Correct Answer: <strong>${item.correct_answer}</strong>
            </div>
        `;
        feedbackList.appendChild(feedCard);
    });
}

// Function triggered when student clicks quiz on Study Plan timeline
function startQuizForMilestone(milestoneId) {
    // Navigate to Quiz Panel
    const quizLink = document.querySelector('.nav-item[data-target="panel-quiz"]');
    if (quizLink) {
        quizLink.click();
        
        // Auto select milestone and click generate
        setTimeout(() => {
            const select = document.getElementById("quiz-milestone-select");
            select.value = milestoneId;
            document.getElementById("btn-generate-quiz").click();
        }, 100);
    }
}

// Populate select tag with user milestones
function populateMilestoneSelect() {
    const select = document.getElementById("quiz-milestone-select");
    select.innerHTML = '<option value="">-- Choose Topic --</option>';
    
    state.milestones.forEach(m => {
        if (m.status !== "completed") {
            const opt = document.createElement("option");
            opt.value = m.id;
            opt.textContent = m.title;
            select.appendChild(opt);
        }
    });
}

// Refresh overall stats and metrics
async function refreshProgress() {
    try {
        const response = await fetch(`${API_BASE}/progress`);
        const stats = await response.json();
        
        state.streak = stats.study_streak || 0;
        state.completionPercentage = stats.completion_percentage || 0;
        state.avgQuizScore = stats.average_quiz_score || 0;
        state.milestones = stats.milestones || [];
        
        // Update DOM elements
        document.getElementById("streak-counter").textContent = state.streak;
        document.getElementById("stat-completion").textContent = `${Math.round(state.completionPercentage)}%`;
        document.getElementById("stat-avg-score").textContent = `${Math.round(state.avgQuizScore)}%`;
        
        const total = stats.total_milestones || 0;
        const completed = stats.completed_milestones || 0;
        document.getElementById("stat-milestones-count").textContent = `${completed}/${total}`;
        
        // Update progress bar
        const fill = document.getElementById("progress-bar-fill");
        fill.style.width = `${state.completionPercentage}%`;
        
        const label = document.getElementById("progress-bar-label");
        label.textContent = total > 0 
            ? `${completed} out of ${total} study milestones master completed.`
            : "Create a study plan to start tracking progress!";
            
        // Render timelines
        renderSyllabusTimeline(state.milestones);
        
        // Render Dashboard Overview next milestones list
        renderOverviewNextMilestones(state.milestones);
    } catch (e) {
        console.error(e);
    }
}

function renderOverviewNextMilestones(milestones) {
    const list = document.getElementById("summary-next-milestones");
    const activeNext = milestones.filter(m => m.status !== "completed").slice(0, 3);
    
    if (activeNext.length === 0) {
        list.innerHTML = milestones.length > 0 
            ? `<li class="empty-state-text">🎉 You completed all study milestones!</li>`
            : `<li class="empty-state-text">No active study plan. Go to the Study Plan tab to generate one!</li>`;
        return;
    }

    list.innerHTML = "";
    activeNext.forEach(m => {
        const li = document.createElement("li");
        li.innerHTML = `
            <span>${m.title}</span>
            <span class="badge" style="cursor:pointer;" onclick="startQuizForMilestone(${m.id})">
                <i class="fa-solid fa-play"></i> Start
            </span>
        `;
        list.appendChild(li);
    });
}

// AI Recommendations tab
function initRecommendationsTab() {
    const refreshBtn = document.getElementById("btn-refresh-recommendations");
    refreshBtn.addEventListener("click", refreshRecommendations);
}

async function refreshRecommendations() {
    const listContainer = document.getElementById("recommendations-box-list");
    const summaryContainer = document.getElementById("summary-recommendations-list");
    
    // Set loaders
    listContainer.innerHTML = `
        <div class="rec-loading">
            <div class="spinner"></div>
            <p>Analyzing progress records...</p>
        </div>
    `;
    summaryContainer.innerHTML = `<p class="empty-state-text">Analyzing...</p>`;

    try {
        const response = await fetch(`${API_BASE}/recommendations`);
        const result = await response.json();
        
        if (response.ok && result.recommendations) {
            const recs = result.recommendations;
            
            // Render on Recommendations Panel
            listContainer.innerHTML = "";
            recs.forEach((rec, idx) => {
                const card = document.createElement("div");
                card.className = "rec-card";
                card.innerHTML = `
                    <div class="rec-spark-icon">
                        <i class="fa-solid fa-lightbulb"></i>
                    </div>
                    <div class="rec-text">
                        <h4>Recommendation ${idx + 1}</h4>
                        <p>${rec}</p>
                    </div>
                `;
                listContainer.appendChild(card);
            });

            // Render on Dashboard Summary
            summaryContainer.innerHTML = "";
            recs.forEach(rec => {
                const div = document.createElement("div");
                div.className = "rec-summary-item";
                div.innerHTML = `
                    <i class="fa-solid fa-circle-arrow-right"></i>
                    <p>${rec}</p>
                `;
                summaryContainer.appendChild(div);
            });
        } else {
            listContainer.innerHTML = `<p class="empty-state-text">Failed to fetch recommendations.</p>`;
            summaryContainer.innerHTML = `<p class="empty-state-text">Failed to fetch recommendations.</p>`;
        }
    } catch (e) {
        console.error(e);
        listContainer.innerHTML = `<p class="empty-state-text">Connection error.</p>`;
        summaryContainer.innerHTML = `<p class="empty-state-text">Connection error.</p>`;
    }
}
