"""
Vercel serverless function entry point for the Flask app.
This module imports and exposes the Flask app for Vercel deployment.
"""
import sys
import os

# Get the root directory (parent of api/)
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Add root directory to path for imports
sys.path.insert(0, ROOT_DIR)

# Change working directory to root for template/static resolution
os.chdir(ROOT_DIR)

from app import app

# Vercel expects an 'app' variable for WSGI
