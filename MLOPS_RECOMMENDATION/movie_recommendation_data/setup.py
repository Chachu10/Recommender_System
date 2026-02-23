#!/usr/bin/env python3
"""
Setup script for data collection system
Run this first to install dependencies and set up the environment
"""

import subprocess
import sys
import os
from pathlib import Path

def install_requirements():
    """Install Python dependencies"""
    print("Installing Python dependencies...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])

def create_config_template():
    """Create config template if it doesn't exist"""
    if not os.path.exists("config.json"):
        print("Config template will be created by the main system.")
        print("Remember to update config.json with your team number!")

def main():
    print("=== Movie Recommendation Data Collection Setup ===")
    
    try:
        install_requirements()
        create_config_template()
        
        print("\n Setup completed successfully!")
        print("\n Next steps:") 
        print("1. Update config.json with your team number")
        print("2. Test run: python data_processing/quick_test.py")
        print("3. Collect Data: python data_processing/data_collection_system.py")
        print("4. Monitor collection with: python data_processing/data_monitoring.py")
        print("5. Train and Evaluate Model: python -m pipeline.cli run-all")
        print("6. Serve with: python serve.py")
        
    except Exception as e:
        print(f"\n Setup failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()