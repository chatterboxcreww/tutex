@echo off
echo ========================================
echo TuteX Flask App Setup
echo ========================================
echo.

echo Step 1: Creating virtual environment...
python -m venv venv
if %errorlevel% neq 0 (
    echo ERROR: Failed to create virtual environment
    pause
    exit /b 1
)
echo Virtual environment created successfully!
echo.

echo Step 2: Activating virtual environment...
call venv\Scripts\activate.bat
echo.

echo Step 3: Installing dependencies...
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo ERROR: Failed to install dependencies
    pause
    exit /b 1
)
echo Dependencies installed successfully!
echo.

echo ========================================
echo IMPORTANT: Firebase Setup Required
echo ========================================
echo.
echo Before running the app, you need to:
echo.
echo 1. Go to Firebase Console: https://console.firebase.google.com/
echo 2. Select your project: tutor-f2942
echo 3. Go to Project Settings ^> Service Accounts
echo 4. Click "Generate New Private Key"
echo 5. Save the file as "serviceAccountKey.json" in this directory
echo.
echo 6. Enable Google Sign-In:
echo    - Go to Authentication ^> Sign-in method
echo    - Enable Google provider
echo.
echo 7. Enable Firestore Database:
echo    - Go to Firestore Database
echo    - Create database in production mode
echo.
echo ========================================
echo.
echo After completing the above steps, run:
echo   python app.py
echo.
echo Then open your browser to: http://localhost:5000
echo.
pause
