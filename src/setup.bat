@echo off
echo ============================================
echo    Shopping List - Starting All Servers
echo ============================================
echo.

:: Check if Python is installed
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python is not installed or not in PATH
    pause
    exit /b 1
)

:: Check if Node.js is installed
node --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Node.js is not installed or not in PATH
    pause
    exit /b 1
)

echo [1/3] Installing Python dependencies...
pip install fastapi uvicorn aiohttp pydantic >nul 2>&1

echo [2/3] Installing Node.js dependencies...
call npm install >nul 2>&1

echo [3/3] Starting servers...
echo.

:: Start Python server nodes in new windows
echo Starting Node 1 (port 8080)...
start "Node1 - Port 8080" cmd /k "set NODE_ID=node1&& python server.py"
timeout /t 1 >nul

echo Starting Node 2 (port 8081)...
start "Node2 - Port 8081" cmd /k "set NODE_ID=node2&& python server.py"
timeout /t 1 >nul

echo Starting Node 3 (port 8082)...
start "Node3 - Port 8082" cmd /k "set NODE_ID=node3&& python server.py"
timeout /t 1 >nul

echo Starting Node 4 (port 8083)...
start "Node4 - Port 8083" cmd /k "set NODE_ID=node4&& python server.py"
timeout /t 1 >nul

echo Starting Node 5 (port 8084)...
start "Node5 - Port 8084" cmd /k "set NODE_ID=node5&& python server.py"
timeout /t 2 >nul

:: Start Node.js client server
echo Starting Client Server (port 8070)...
start "Client Server - Port 8070" cmd /k "node local_db.js"
timeout /t 2 >nul

echo.
echo ============================================
echo    All servers started successfully!
echo ============================================
echo.
echo Server nodes running:
echo   - Node 1: http://localhost:8080
echo   - Node 2: http://localhost:8081
echo   - Node 3: http://localhost:8082
echo   - Node 4: http://localhost:8083
echo   - Node 5: http://localhost:8084
echo.
echo Client server:
echo   - Web UI: http://localhost:8070
echo.
echo Opening browser...
timeout /t 2 >nul
start http://localhost:8070

echo.
echo Press any key to STOP all servers...
pause >nul

echo.
echo Stopping all servers...
taskkill /FI "WINDOWTITLE eq Node1*" /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Node2*" /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Node3*" /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Node4*" /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Node5*" /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Client*" /F >nul 2>&1

echo All servers stopped.
pause
