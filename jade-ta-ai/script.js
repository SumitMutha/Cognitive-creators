document.addEventListener('DOMContentLoaded', (event) => {
    const token = localStorage.getItem('auth_token');
    if (!token && window.location.pathname !== '/login.html') {
        window.location.href = 'login.html';
    }
});

async function makeAuthenticatedRequest(url, method, body) {
    const token = localStorage.getItem('auth_token');
    const headers = {
        'Authorization': `Bearer ${token}`
    };

    if (body instanceof FormData) {
        // We do not set Content-Type for FormData, the browser does it automatically
    } else {
        headers['Content-Type'] = 'application/json';
    }

    const response = await fetch(url, {
        method: method,
        headers: headers,
        body: body,
    });

    if (response.status === 401) {
        localStorage.removeItem('auth_token');
        window.location.href = 'login.html';
        return;
    }

    return response;
}

// --- ALL HELPER FUNCTIONS MOVED TO THE TOP ---
async function getPanelSuggestions(jobDescription) {
    const panelListDiv = document.getElementById('panel-list');
    panelListDiv.innerHTML = '<p class="placeholder-text"><i class="fas fa-circle-notch fa-spin icon-spacing"></i> Generating panel suggestions...</p>';

    const formData = new FormData();
    formData.append('job_description', jobDescription);

    try {
        const response = await makeAuthenticatedRequest('http://127.0.0.1:8000/suggest_panel/', 'POST', formData);

        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(`HTTP error! Status: ${response.status}: ${JSON.stringify(errorData.detail)}`);
        }
        
        const data = await response.json();
        
        panelListDiv.innerHTML = '';
        data.suggestions.forEach(suggestion => {
            const panelCard = document.createElement('div');
            panelCard.className = 'candidate-card';
            panelCard.innerHTML = `
                <h3><i class="fas fa-user-check icon-spacing"></i> ${suggestion.name}</h3>
                <div class="similarity-score">Relevance: <span>${(suggestion.similarity * 100).toFixed(2)}%</span></div>
                <p><strong>Skills:</strong> ${suggestion.skills}</p>
            `;
            panelListDiv.appendChild(panelCard);
        });
        
    } catch (error) {
        panelListDiv.innerHTML = `<p class="placeholder-text" style="color:red;"><i class="fas fa-exclamation-circle icon-spacing"></i> Error: ${error.message}</p>`;
        console.error('Error:', error);
    }
}

function copyEmailDraft() {
    const draftContent = document.getElementById('draft-content');
    const copySuccessSpan = document.getElementById('copy-success');
    
    const tempTextArea = document.createElement('textarea');
    tempTextArea.value = draftContent.textContent;
    document.body.appendChild(tempTextArea);
    
    tempTextArea.select();
    document.execCommand('copy');
    
    document.body.removeChild(tempTextArea);
    
    copySuccessSpan.style.display = 'inline';
    setTimeout(() => {
        copySuccessSpan.style.display = 'none';
    }, 2000);
}

function copyOnboardingDraft() {
    const draftContent = document.getElementById('onboarding-draft-content');
    const copySuccessSpan = document.getElementById('onboarding-copy-success');
    
    const tempTextArea = document.createElement('textarea');
    tempTextArea.value = draftContent.textContent;
    document.body.appendChild(tempTextArea);
    
    tempTextArea.select();
    document.execCommand('copy');
    
    document.body.removeChild(tempTextArea);
    
    copySuccessSpan.style.display = 'inline';
    setTimeout(() => {
        copySuccessSpan.style.display = 'none';
    }, 2000);
}

// --- EVENT LISTENERS FOR FORMS ---
document.getElementById('uploadForm').addEventListener('submit', async function(event) {
    event.preventDefault(); // Prevent default form submission and page reload

    const resultsDiv = document.getElementById('results');
    const candidateListDiv = document.getElementById('candidate-list');
    const submitBtn = document.getElementById('submitBtn');
    const buttonText = document.getElementById('button-text');
    const loadingSpinner = document.getElementById('loadingSpinner');
    const schedulingSection = document.getElementById('scheduling-section');
    const panelSuggestionSection = document.getElementById('panel-suggestion-section');
    const onboardingSection = document.getElementById('onboarding-section');

    resultsDiv.style.display = 'block';
    candidateListDiv.innerHTML = '<p class="placeholder-text"><i class="fas fa-circle-notch fa-spin icon-spacing"></i> Processing resumes... please wait.</p>';
    submitBtn.disabled = true;
    buttonText.style.display = 'none';
    loadingSpinner.style.display = 'inline-block';
    schedulingSection.style.display = 'none';
    panelSuggestionSection.style.display = 'none';
    onboardingSection.style.display = 'none';

    const formData = new FormData(this);
    const jobDescription = formData.get('job_description');

    try {
        const response = await makeAuthenticatedRequest('http://127.0.0.1:8000/screen_and_standardize/', 'POST', formData);

        if (!response.ok) {
            const errorData = await response.json();
            const errorMessage = errorData.detail ? errorData.detail[0].msg : JSON.stringify(errorData);
            throw new Error(`Invalid data sent to API: ${errorMessage}. Please check the form data.`);
        }

        const data = await response.json();
        
        candidateListDiv.innerHTML = '';
        if (data.top_candidates && data.top_candidates.length > 0) {
            data.top_candidates.forEach(candidate => {
                const candidateCard = document.createElement('div');
                candidateCard.className = 'candidate-card';
                
                let standardizedJsonHtml = '<p>No standardized data available.</p>';

                if (candidate.standardized_json) {
                    standardizedJsonHtml = `
                        <div class="standardized-data-toggle" data-target="json-content-${candidate.filename.replace(/\./g, '-')}" aria-expanded="false">
                            <i class="fas fa-chevron-down"></i> View Standardized Data
                        </div>
                        <pre id="json-content-${candidate.filename.replace(/\./g, '-')}" class="standardized-json-content" style="display:none;">${JSON.stringify(candidate.standardized_json, null, 2)}</pre>
                    `;
                }

                candidateCard.innerHTML = `
                    <h3><i class="fas fa-user-tie icon-spacing"></i> ${candidate.filename}</h3>
                    <div class="similarity-score">Similarity: <span>${(candidate.similarity * 100).toFixed(2)}%</span></div>
                    ${standardizedJsonHtml}
                    <div id="questions-container-${candidate.filename.replace(/\./g, '-')}" style="margin-top: 1em;"></div>
                `;
                candidateListDiv.appendChild(candidateCard);
            });

            document.querySelectorAll('.standardized-data-toggle').forEach(toggle => {
                toggle.addEventListener('click', function() {
                    const targetId = this.dataset.target;
                    const targetElement = document.getElementById(targetId);
                    if (targetElement) {
                        const isExpanded = this.getAttribute('aria-expanded') === 'true';
                        targetElement.style.display = isExpanded ? 'none' : 'block';
                        this.setAttribute('aria-expanded', !isExpanded);
                        this.querySelector('i').classList.toggle('fa-chevron-down', isExpanded);
                        this.querySelector('i').classList.toggle('fa-chevron-up', !isExpanded);
                    }
                });
            });

            schedulingSection.style.display = 'block';
            panelSuggestionSection.style.display = 'block';
            onboardingSection.style.display = 'block';
            
            const topCandidateJson = data.top_candidates[0].standardized_json;
            if (topCandidateJson && topCandidateJson.name) {
                document.getElementById('candidate_name').value = topCandidateJson.name;
                document.getElementById('onboarding_name').value = topCandidateJson.name;
            }

            await getPanelSuggestions(jobDescription);

        } else {
            candidateListDiv.innerHTML = '<p class="placeholder-text">No candidates were processed or found.</p>';
        }

    } catch (error) {
        candidateListDiv.innerHTML = `<p class="placeholder-text" style="color:red;"><i class="fas fa-exclamation-circle icon-spacing"></i> Error: ${error.message}</p>`;
        console.error('Error:', error);
    } finally {
        submitBtn.disabled = false;
        buttonText.style.display = 'inline-block';
        loadingSpinner.style.display = 'none';
    }
});

document.getElementById('schedulingForm').addEventListener('submit', async function(event) {
    event.preventDefault();
    
    const draftDivContainer = document.getElementById('email-draft-container');
    const draftContent = document.getElementById('draft-content');
    const scheduleBtn = document.getElementById('scheduleBtn');
    const scheduleButtonText = document.getElementById('schedule-button-text');
    const scheduleSpinner = document.getElementById('scheduleSpinner');
    const copySuccessSpan = document.getElementById('copy-success');
    const calendarInviteBtn = document.getElementById('calendar-invite-btn');

    scheduleBtn.disabled = true;
    scheduleButtonText.style.display = 'none';
    scheduleSpinner.style.display = 'inline-block';
    draftDivContainer.style.display = 'block';
    draftContent.textContent = 'Generating email draft...';
    copySuccessSpan.style.display = 'none';
    calendarInviteBtn.style.display = 'none';

    const formData = new FormData(this);

    try {
        const response = await makeAuthenticatedRequest('http://127.0.0.1:8000/schedule_interview/', 'POST', formData);

        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(`HTTP error! Status: ${response.status}: ${JSON.stringify(errorData.detail)}`);
        }

        const data = await response.json();
        
        draftContent.textContent = data.email_draft;
        
        calendarInviteBtn.href = data.calendar_url;
        calendarInviteBtn.style.display = 'inline-flex';
        
    } catch (error) {
        draftContent.textContent = `Error generating email: ${error.message}`;
        console.error('Error:', error);
    } finally {
        scheduleBtn.disabled = false;
        scheduleButtonText.style.display = 'inline-block';
        scheduleSpinner.style.display = 'none';
    }
});

document.getElementById('onboardingForm').addEventListener('submit', async function(event) {
    event.preventDefault();
    
    const draftDivContainer = document.getElementById('onboarding-draft-container');
    const draftContent = document.getElementById('onboarding-draft-content');
    const onboardingBtn = document.getElementById('onboardingBtn');
    const onboardingButtonText = document.getElementById('onboarding-button-text');
    const onboardingSpinner = document.getElementById('onboardingSpinner');
    const copySuccessSpan = document.getElementById('onboarding-copy-success');

    onboardingBtn.disabled = true;
    onboardingButtonText.style.display = 'none';
    onboardingSpinner.style.display = 'inline-block';
    draftDivContainer.style.display = 'block';
    draftContent.textContent = 'Generating email draft...';
    copySuccessSpan.style.display = 'none';

    const formData = new FormData(this);

    try {
        const response = await makeAuthenticatedRequest('http://127.0.0.1:8000/generate_onboarding_message/', 'POST', formData);

        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(`HTTP error! Status: ${response.status}: ${JSON.stringify(errorData.detail)}`);
        }

        const data = await response.json();
        draftContent.textContent = data.email_draft;
        
    } catch (error) {
        draftContent.textContent = `Error generating email: ${error.message}`;
        console.error('Error:', error);
    } finally {
        onboardingBtn.disabled = false;
        onboardingButtonText.style.display = 'inline-block';
        onboardingSpinner.style.display = 'none';
    }
});

function copyEmailDraft() {
    const draftContent = document.getElementById('draft-content');
    const copySuccessSpan = document.getElementById('copy-success');
    
    const tempTextArea = document.createElement('textarea');
    tempTextArea.value = draftContent.textContent;
    document.body.appendChild(tempTextArea);
    
    tempTextArea.select();
    document.execCommand('copy');
    
    document.body.removeChild(tempTextArea);
    
    copySuccessSpan.style.display = 'inline';
    setTimeout(() => {
        copySuccessSpan.style.display = 'none';
    }, 2000);
}

function copyOnboardingDraft() {
    const draftContent = document.getElementById('onboarding-draft-content');
    const copySuccessSpan = document.getElementById('onboarding-copy-success');
    
    const tempTextArea = document.createElement('textarea');
    tempTextArea.value = draftContent.textContent;
    document.body.appendChild(tempTextArea);
    
    tempTextArea.select();
    document.execCommand('copy');
    
    document.body.removeChild(tempTextArea);
    
    copySuccessSpan.style.display = 'inline';
    setTimeout(() => {
        copySuccessSpan.style.display = 'none';
    }, 2000);
}