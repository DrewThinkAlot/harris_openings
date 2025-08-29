#!/usr/bin/env python3
"""
Harris County Restaurant Openings Web Interface - Enhanced Version
A simple Flask web application to run the hybrid pipeline from a web browser with real-time batch tracking.
"""

import os
import subprocess
import threading
import time
import re
from datetime import datetime
from flask import Flask, render_template, request, jsonify, send_file
from pathlib import Path
import pandas as pd

app = Flask(__name__)

# Enhanced global variables to track pipeline status with batch information
pipeline_status = {
    'running': False,
    'current_step': '',
    'progress': 0,
    'start_time': None,
    'output_file': None,
    'error': None,
    'current_batch': 0,
    'total_batches': 0,
    'current_query': '',
    'completed_batches': 0,
    'batch_progress': 0
}

def run_pipeline_async():
    """Run the hybrid pipeline in a separate thread with batch tracking"""
    global pipeline_status
    
    try:
        pipeline_status['running'] = True
        pipeline_status['current_step'] = 'Initializing pipeline...'
        pipeline_status['progress'] = 5
        pipeline_status['start_time'] = datetime.now()
        pipeline_status['error'] = None
        pipeline_status['current_batch'] = 0
        pipeline_status['total_batches'] = 10  # Based on typical pipeline structure
        pipeline_status['current_query'] = ''
        pipeline_status['completed_batches'] = 0
        pipeline_status['batch_progress'] = 0
        
        # Run the hybrid pipeline
        pipeline_status['current_step'] = 'Running hybrid pipeline discovery...'
        pipeline_status['progress'] = 10
        
        # Execute the pipeline command with real-time monitoring
        process = subprocess.Popen(
            ['python', '-m', 'src.pipeline', 'hybrid-run'],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=Path(__file__).parent,
            bufsize=1,
            universal_newlines=True
        )
        
        # Monitor the process output in real-time
        while True:
            output = process.stdout.readline()
            if output == '' and process.poll() is not None:
                break
            if output:
                # Parse batch information from logs
                batch_info = parse_batch_info(output)
                if batch_info:
                    update_batch_status(batch_info)
        
        # Wait for process to complete
        return_code = process.poll()
        
        pipeline_status['current_step'] = 'Processing results...'
        pipeline_status['progress'] = 80
        
        if return_code == 0:
            # Find the output file
            output_dir = Path('output')
            hybrid_files = list(output_dir.glob('hybrid_*.csv'))
            if hybrid_files:
                latest_file = max(hybrid_files, key=lambda x: x.stat().st_mtime)
                pipeline_status['output_file'] = str(latest_file)
            
            pipeline_status['current_step'] = 'Pipeline completed successfully!'
            pipeline_status['progress'] = 100
            pipeline_status['current_batch'] = pipeline_status['total_batches']
            pipeline_status['completed_batches'] = pipeline_status['total_batches']
            pipeline_status['batch_progress'] = 100
        else:
            stderr_output = process.stderr.read()
            pipeline_status['error'] = f"Pipeline failed: {stderr_output}"
            pipeline_status['current_step'] = 'Pipeline failed'
            
    except Exception as e:
        pipeline_status['error'] = str(e)
        pipeline_status['current_step'] = 'Pipeline failed'
    
    finally:
        pipeline_status['running'] = False

def parse_batch_info(log_line):
    """Parse batch information from log lines"""
    batch_info = {}
    
    # Match batch processing lines
    batch_match = re.search(r'Processing batch (\d+)/(\d+)', log_line)
    if batch_match:
        batch_info['current_batch'] = int(batch_match.group(1))
        batch_info['total_batches'] = int(batch_match.group(2))
        batch_info['type'] = 'batch_start'
        return batch_info
    
    # Match search queries
    query_match = re.search(r'Searching: (.+?)\.\.\.', log_line)
    if query_match:
        batch_info['current_query'] = query_match.group(1)
        batch_info['type'] = 'query'
        return batch_info
    
    # Match successful results
    if 'Found' in log_line and 'results' in log_line:
        batch_info['type'] = 'results_found'
        return batch_info
    
    return None

def update_batch_status(batch_info):
    """Update batch status based on parsed information"""
    global pipeline_status
    
    if batch_info['type'] == 'batch_start':
        pipeline_status['current_batch'] = batch_info['current_batch']
        pipeline_status['total_batches'] = batch_info['total_batches']
        pipeline_status['completed_batches'] = batch_info['current_batch'] - 1
        pipeline_status['current_step'] = f'Processing batch {batch_info["current_batch"]}/{batch_info["total_batches"]}'
        
        # Calculate overall progress based on batch completion
        base_progress = 10  # Start of discovery phase
        batch_progress_range = 60  # Progress range for discovery phase (10-70%)
        pipeline_status['batch_progress'] = (batch_info['current_batch'] - 1) / batch_info['total_batches'] * 100
        pipeline_status['progress'] = base_progress + (batch_progress_range * (batch_info['current_batch'] - 1) / batch_info['total_batches'])
        
    elif batch_info['type'] == 'query':
        pipeline_status['current_query'] = batch_info['current_query']
        
    elif batch_info['type'] == 'results_found':
        # Small progress increment for each successful query
        if pipeline_status['current_batch'] > 0:
            batch_increment = 1.0 / (pipeline_status['total_batches'] * 3)  # Assuming 3 queries per batch
            pipeline_status['progress'] = min(70, pipeline_status['progress'] + batch_increment)

@app.route('/')
def index():
    """Main dashboard page"""
    return render_template('index_enhanced.html', status=pipeline_status)

@app.route('/run-pipeline', methods=['POST'])
def run_pipeline():
    """Start the pipeline execution"""
    global pipeline_status
    
    if pipeline_status['running']:
        return jsonify({'error': 'Pipeline is already running'}), 400
    
    # Start pipeline in background thread
    thread = threading.Thread(target=run_pipeline_async)
    thread.daemon = True
    thread.start()
    
    return jsonify({'message': 'Pipeline started successfully'})

@app.route('/pipeline-status')
def get_pipeline_status():
    """Get current pipeline status"""
    return jsonify(pipeline_status)

@app.route('/download-results')
def download_results():
    """Download the latest results file"""
    if pipeline_status['output_file'] and Path(pipeline_status['output_file']).exists():
        return send_file(
            pipeline_status['output_file'],
            as_attachment=True,
            download_name=f"harris_openings_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        )
    else:
        return jsonify({'error': 'No results file available'}), 404

@app.route('/results-preview')
def results_preview():
    """Get a preview of the results"""
    try:
        if pipeline_status['output_file'] and Path(pipeline_status['output_file']).exists():
            df = pd.read_csv(pipeline_status['output_file'])
            
            # Convert to list of dicts for JSON response
            preview_data = df.head(10).to_dict('records')
            
            return jsonify({
                'columns': list(df.columns),
                'data': preview_data,
                'total_rows': len(df),
                'preview_rows': len(preview_data)
            })
        else:
            return jsonify({'error': 'No results file available'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=8080)
