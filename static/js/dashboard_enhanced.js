// Harris County Restaurant Pipeline Dashboard JavaScript - Enhanced Version

let statusUpdateInterval;

function initDashboard() {
    // Start status updates
    statusUpdateInterval = setInterval(updateStatus, 1000); // More frequent updates for batch tracking
    
    // Initial status update
    updateStatus();
}

async function runPipeline() {
    const runBtn = document.getElementById('runPipelineBtn');
    const originalText = runBtn.innerHTML;
    
    try {
        // Disable button and show loading
        runBtn.disabled = true;
        runBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Starting...';
        
        const response = await fetch('/run-pipeline', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            }
        });
        
        if (response.ok) {
            showAlert('Pipeline started successfully!', 'info');
            // Enable frequent updates while running
            clearInterval(statusUpdateInterval);
            statusUpdateInterval = setInterval(updateStatus, 500); // Very frequent updates for batch tracking
        } else {
            const error = await response.json();
            showAlert('Error: ' + error.error, 'danger');
            runBtn.disabled = false;
            runBtn.innerHTML = originalText;
        }
    } catch (error) {
        showAlert('Network error: ' + error.message, 'danger');
        runBtn.disabled = false;
        runBtn.innerHTML = originalText;
    }
}

async function updateStatus() {
    try {
        const response = await fetch('/pipeline-status');
        const status = await response.json();
        
        updateStatusDisplay(status);
        
        // If pipeline is not running, reduce update frequency
        if (!status.running && statusUpdateInterval) {
            clearInterval(statusUpdateInterval);
            statusUpdateInterval = setInterval(updateStatus, 3000);
        }
        
    } catch (error) {
        console.error('Error updating status:', error);
    }
}

function updateStatusDisplay(status) {
    const statusText = document.getElementById('statusText');
    const progressBar = document.getElementById('progressBar');
    const progressText = document.getElementById('progressText');
    const batchProgressBar = document.getElementById('batchProgressBar');
    const batchText = document.getElementById('batchText');
    const runBtn = document.getElementById('runPipelineBtn');
    const downloadBtn = document.getElementById('downloadBtn');
    const currentStepAlert = document.getElementById('currentStepAlert');
    const currentStepText = document.getElementById('currentStepText');
    const currentQueryAlert = document.getElementById('currentQueryAlert');
    const currentQueryText = document.getElementById('currentQueryText');
    const batchDetailsCard = document.getElementById('batchDetailsCard');
    const errorAlert = document.getElementById('errorAlert');
    const errorText = document.getElementById('errorText');
    const lastRunTime = document.getElementById('lastRunTime');
    
    // Update batch information displays
    const currentBatchDisplay = document.getElementById('currentBatchDisplay');
    const totalBatchesDisplay = document.getElementById('totalBatchesDisplay');
    const completedBatchesDisplay = document.getElementById('completedBatchesDisplay');
    const detailedBatchProgressBar = document.getElementById('detailedBatchProgressBar');
    const batchProgressText = document.getElementById('batchProgressText');
    
    // Update status badge
    if (status.running) {
        statusText.className = 'badge bg-success status-running';
        statusText.textContent = 'Running';
        runBtn.disabled = true;
        runBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Running...';
    } else if (status.error) {
        statusText.className = 'badge bg-danger';
        statusText.textContent = 'Error';
        runBtn.disabled = false;
        runBtn.innerHTML = '<i class="fas fa-play"></i> Run Pipeline';
        errorAlert.style.display = 'block';
        errorText.textContent = status.error;
    } else if (status.output_file) {
        statusText.className = 'badge bg-success';
        statusText.textContent = 'Completed';
        runBtn.disabled = false;
        runBtn.innerHTML = '<i class="fas fa-play"></i> Run Pipeline';
        downloadBtn.style.display = 'inline-block';
        
        // Load results preview
        loadResultsPreview();
    } else {
        statusText.className = 'badge bg-secondary';
        statusText.textContent = 'Ready';
        runBtn.disabled = false;
        runBtn.innerHTML = '<i class="fas fa-play"></i> Run Pipeline';
        downloadBtn.style.display = 'none';
    }
    
    // Update overall progress
    progressBar.style.width = status.progress + '%';
    progressText.textContent = status.progress.toFixed(1) + '%';
    
    // Update batch progress
    if (status.current_batch && status.total_batches) {
        const batchProgress = (status.current_batch / status.total_batches) * 100;
        batchProgressBar.style.width = batchProgress + '%';
        batchText.textContent = `Batch ${status.current_batch}/${status.total_batches}`;
        
        // Show batch details card
        batchDetailsCard.style.display = 'block';
        
        // Update detailed batch information
        currentBatchDisplay.textContent = status.current_batch;
        totalBatchesDisplay.textContent = status.total_batches;
        completedBatchesDisplay.textContent = status.completed_batches || 0;
        detailedBatchProgressBar.style.width = status.batch_progress + '%';
        batchProgressText.textContent = `Batch Progress: ${status.batch_progress.toFixed(1)}%`;
    } else {
        batchProgressBar.style.width = '0%';
        batchText.textContent = 'Batch 0/0';
        batchDetailsCard.style.display = 'none';
    }
    
    // Update current step
    if (status.current_step) {
        currentStepAlert.style.display = status.running ? 'block' : 'none';
        currentStepText.textContent = status.current_step;
    } else {
        currentStepAlert.style.display = 'none';
    }
    
    // Update current query
    if (status.current_query) {
        currentQueryAlert.style.display = 'block';
        currentQueryText.textContent = status.current_query;
    } else {
        currentQueryAlert.style.display = 'none';
    }
    
    // Hide error if no error
    if (!status.error) {
        errorAlert.style.display = 'none';
    }
    
    // Update last run time
    if (status.start_time) {
        const startTime = new Date(status.start_time);
        lastRunTime.textContent = startTime.toLocaleString();
    }
}

async function loadResultsPreview() {
    try {
        const response = await fetch('/results-preview');
        if (response.ok) {
            const data = await response.json();
            displayResults(data);
        }
    } catch (error) {
        console.error('Error loading results:', error);
    }
}

function displayResults(data) {
    const resultsCard = document.getElementById('resultsCard');
    const tableHeader = document.getElementById('tableHeader');
    const tableBody = document.getElementById('tableBody');
    const previewCount = document.getElementById('previewCount');
    const totalCount = document.getElementById('totalCount');
    
    // Clear existing content
    tableHeader.innerHTML = '';
    tableBody.innerHTML = '';
    
    if (data.columns && data.data) {
        // Create header
        data.columns.forEach(column => {
            const th = document.createElement('th');
            th.textContent = column.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
            tableHeader.appendChild(th);
        });
        
        // Create rows
        data.data.forEach(row => {
            const tr = document.createElement('tr');
            data.columns.forEach(column => {
                const td = document.createElement('td');
                let value = row[column];
                
                // Format specific columns
                if (column === 'quality_score' && value) {
                    const score = parseFloat(value);
                    const qualityClass = score >= 0.8 ? 'quality-high' : score >= 0.6 ? 'quality-medium' : 'quality-low';
                    td.innerHTML = `<span class="${qualityClass}"><i class="fas fa-star"></i> ${score.toFixed(2)}</span>`;
                } else if (column === 'opening_date' && value) {
                    td.textContent = new Date(value).toLocaleDateString();
                } else if (column === 'emails' || column === 'phones') {
                    td.textContent = value || '-';
                } else {
                    td.textContent = value || '-';
                }
                
                tr.appendChild(td);
            });
            tableBody.appendChild(tr);
        });
        
        // Update counts
        previewCount.textContent = data.preview_rows;
        totalCount.textContent = data.total_rows;
        
        // Show results card
        resultsCard.style.display = 'block';
    }
}

function downloadResults() {
    window.location.href = '/download-results';
}

function showAlert(message, type) {
    // Create alert element
    const alertDiv = document.createElement('div');
    alertDiv.className = `alert alert-${type} alert-dismissible fade show`;
    alertDiv.innerHTML = `
        ${message}
        <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
    `;
    
    // Insert at top of main content
    const mainContent = document.querySelector('main');
    mainContent.insertBefore(alertDiv, mainContent.firstChild);
    
    // Auto-dismiss after 5 seconds
    setTimeout(() => {
        if (alertDiv.parentNode) {
            alertDiv.remove();
        }
    }, 5000);
}

// Initialize when page loads
document.addEventListener('DOMContentLoaded', initDashboard);
