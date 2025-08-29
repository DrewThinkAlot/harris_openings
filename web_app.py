#!/usr/bin/env python3
"""
Harris County Restaurant Openings Web Interface
A simple Flask web application to run the hybrid pipeline from a web browser.
"""

import os
import subprocess
import threading
import time
from datetime import datetime
from flask import Flask, render_template, request, jsonify, send_file
from pathlib import Path
import pandas as pd

app = Flask(__name__)

# Global variables to track pipeline status
pipeline_status = {
    'running': False,
    'current_step': '',
    'progress': 0,
    'start_time': None,
    'output_file': None,
    'error': None
}

def run_pipeline_async():
    """Run the hybrid pipeline in a separate thread"""
    global pipeline_status
    
    try:
        pipeline_status['running'] = True
        pipeline_status['current_step'] = 'Initializing pipeline...'
        pipeline_status['progress'] = 10
        pipeline_status['start_time'] = datetime.now()
        pipeline_status['error'] = None
        
        # Run the hybrid pipeline
        pipeline_status['current_step'] = 'Running hybrid pipeline discovery...'
        pipeline_status['progress'] = 30
        
        # Execute the pipeline command
        result = subprocess.run(
            ['python', '-m', 'src.pipeline', 'hybrid-run'],
            capture_output=True,
            text=True,
            cwd=Path(__file__).parent
        )
        
        pipeline_status['current_step'] = 'Processing results...'
        pipeline_status['progress'] = 80
        
        if result.returncode == 0:
            # Find the output file
            output_dir = Path('output')
            hybrid_files = list(output_dir.glob('hybrid_*.csv'))
            if hybrid_files:
                latest_file = max(hybrid_files, key=lambda x: x.stat().st_mtime)
                pipeline_status['output_file'] = str(latest_file)
            
            pipeline_status['current_step'] = 'Pipeline completed successfully!'
            pipeline_status['progress'] = 100
        else:
            pipeline_status['error'] = f"Pipeline failed: {result.stderr}"
            pipeline_status['current_step'] = 'Pipeline failed'
            
    except Exception as e:
        pipeline_status['error'] = str(e)
        pipeline_status['current_step'] = 'Pipeline failed'
    
    finally:
        pipeline_status['running'] = False

@app.route('/')
def index():
    """Main dashboard page"""
    return render_template('index.html', status=pipeline_status)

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
    app.run(debug=True, host='0.0.0.0', port=5000)
