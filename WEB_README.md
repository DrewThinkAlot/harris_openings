# Harris County Restaurant Pipeline - Web Interface

A simple web dashboard to run the hybrid restaurant discovery pipeline from your browser.

## 🚀 Quick Start

1. **Install web dependencies:**
   ```bash
   pip install -r requirements-web.txt
   ```

2. **Run the web app:**
   ```bash
   python web_app.py
   ```
   
   Or use the convenience script:
   ```bash
   python run_web_app.py
   ```

3. **Open your browser:**
   ```
   http://localhost:5000
   ```

## 📱 Features

### Dashboard
- **Real-time Pipeline Status**: See current pipeline progress and status
- **Live Progress Updates**: Monitor pipeline execution in real-time
- **Results Preview**: View discovered restaurants in a table
- **Quality Scores**: See AI-validated quality scores and government data matches
- **Download Results**: Export pipeline results as CSV

### Pipeline Integration
- **Hybrid Pipeline**: Runs the complete hybrid pipeline (Direct API + AI validation)
- **Background Execution**: Pipeline runs in background, UI stays responsive
- **Error Handling**: Clear error messages and recovery options
- **Status Tracking**: Persistent status updates during execution

## 🏗️ Architecture

### Files Created
```
├── web_app.py              # Main Flask application
├── run_web_app.py          # Convenience launcher script
├── requirements-web.txt    # Web dependencies
├── templates/
│   └── index.html          # Main dashboard template
└── static/
    ├── css/
    │   └── style.css       # Dashboard styling
    └── js/
        └── dashboard.js    # Frontend JavaScript
```

### API Endpoints
- `GET /` - Main dashboard
- `POST /run-pipeline` - Start pipeline execution
- `GET /pipeline-status` - Get current status
- `GET /download-results` - Download CSV results
- `GET /results-preview` - Get results preview data

## 🎯 Usage

1. **Start the Web App**:
   ```bash
   python web_app.py
   ```

2. **Access Dashboard**: Open `http://localhost:5000`

3. **Run Pipeline**: Click the "Run Pipeline" button

4. **Monitor Progress**: Watch real-time updates:
   - Current step description
   - Progress percentage
   - Status indicators

5. **View Results**: 
   - Preview table shows first 10 results
   - Quality scores and government matches
   - Opening dates and contact information

6. **Download Results**: Click "Download Results" to get full CSV

## ⚙️ Configuration

Make sure your `.env` file contains:
```
FIRECRAWL_API_KEY=your_api_key_here
```

Optional settings for Ollama (if using CrewAI):
```
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=gpt-oss:120b
USE_OLLAMA=true
```

## 🔧 Troubleshooting

### Port Already in Use
If port 5000 is busy:
```bash
# Use a different port
python web_app.py --port 8000
```

### Missing Dependencies
```bash
pip install -r requirements-web.txt
```

### Pipeline Errors
- Check `.env` file has valid FIRECRAWL_API_KEY
- Ensure Ollama is running if using CrewAI features
- Check logs in `logs/` directory for detailed errors

## 🎨 Customization

### Styling
Edit `static/css/style.css` to customize appearance.

### Templates
Modify `templates/index.html` to change the dashboard layout.

### JavaScript
Update `static/js/dashboard.js` to modify frontend behavior.

## �� Pipeline Output

The web interface runs the **Hybrid Pipeline** which produces:
- Restaurant names and opening dates
- Contact information (emails, phones)
- Quality scores (0.0-1.0)
- Government data matches (TABC licenses, building permits)
- AI enrichment insights
- Source URLs and contact verification

Results are saved to `output/hybrid_harris_openings.csv` and can be downloaded from the dashboard.

---

**Happy Restaurant Hunting! 🍽️**
