@echo off
echo ========================================
echo Windows Clock Synchronization Fix
echo ========================================
echo.
echo This script will help fix the clock synchronization issue.
echo You need to run this as Administrator.
echo.
echo Right-click this file and select "Run as administrator"
echo.
pause

echo.
echo Step 1: Stopping Windows Time service...
net stop w32time

echo.
echo Step 2: Configuring time server...
w32tm /config /manualpeerlist:"time.google.com time.windows.com" /syncfromflags:manual /reliable:YES /update

echo.
echo Step 3: Starting Windows Time service...
net start w32time

echo.
echo Step 4: Forcing time synchronization...
w32tm /resync /force

echo.
echo Step 5: Checking sync status...
w32tm /query /status

echo.
echo ========================================
echo Clock synchronization complete!
echo ========================================
echo.
echo Now you can:
echo 1. Close all browser tabs
echo 2. Go to http://localhost:5000
echo 3. Try signing in again
echo.
pause
