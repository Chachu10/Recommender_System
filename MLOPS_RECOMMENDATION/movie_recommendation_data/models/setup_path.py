"""
Setup script to add models to Python path
This helps with import resolution in IDEs and linters
"""
import sys
from pathlib import Path

# Add the models directory to Python path
models_dir = Path(__file__).parent
if str(models_dir) not in sys.path:
    sys.path.insert(0, str(models_dir))
