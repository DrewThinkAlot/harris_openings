#!/usr/bin/env python3
"""
Script to run the Harris County Restaurant Pipeline Web Interface
"""

import os
import sys
import subprocess
from pathlib import Path

def check_dependencies():
    """Check if required packages are installed"""
    try:
        import flask
        import pandas
        import requests
        print("✅ All required packages are installed")
        return True
    except ImportError as e:
        print(f"❌ Missing dependency: {e}")
        print("Please install required packages:")
        print("pip install -r requirements-web.txt")
        return False

def install_dependencies():
    """Install required dependencies"""
    print("📦 Installing dependencies...")
    try:
        subprocess.run([
            sys.executable, "-m", "pip", "install", "-r", "requirements-web.txt"
        ], check=True)
        print("✅ Dependencies installed successfully")
        return True
    except subprocess.CalledProcessError:
        print("❌ Failed to install dependencies")
        return False

def main():
    """Main function to run the web app"""
    print("🚀 Harris County Restaurant Pipeline Web Interface")
    print("=" * 60)
    
    # Check if we're in the right directory
    if not Path("web_app.py").exists():
        print("❌ web_app.py not found. Please run this script from the harris_openings directory.")
        sys.exit(1)
    
    # Check dependencies
    if not check_dependencies():
        if input("Install missing dependencies? (y/n): ").lower().startswith('y'):
            if not install_dependencies():
                sys.exit(1)
        else:
            print("Please install dependencies manually:")
            print("pip install -r requirements-web.txt")
            sys.exit(1)
    
    # Check for .env file
    if not Path(".env").exists():
        print("⚠️  .env file not found. Please create one with your FIRECRAWL_API_KEY")
        if Path(".env.sample").exists():
            print("   You can copy .env.sample to .env and edit it")
    
    print("\n🌐 Starting web server...")
    print("📱 Open your browser to: http://localhost:5000")
    print("⏹️  Press Ctrl+C to stop the server")
    print("=" * 60)
    
    # Run the Flask app
    try:
        subprocess.run([sys.executable, "web_app.py"], check=True)
    except KeyboardInterrupt:
        print("\n👋 Web server stopped")
    except subprocess.CalledProcessError as e:
        print(f"❌ Error running web app: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
