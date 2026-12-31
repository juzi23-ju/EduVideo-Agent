# Dot-source this file before working in EduVideo Agent:
#   . D:\Projects\EduVideoAgent\scripts\env.ps1
# Keeps caches, browsers and temp files on D: instead of C:.
$Root = 'D:\Projects\EduVideoAgent'
$env:EDUVIDEO_ROOT = $Root
$env:UV_CACHE_DIR = "$Root\.cache\uv"
$env:UV_PYTHON_INSTALL_DIR = "$Root\.tools\python"
$env:UV_PYTHON_BIN_DIR = "$Root\.tools\bin"
$env:PIP_CACHE_DIR = "$Root\.cache\pip"
$env:PLAYWRIGHT_BROWSERS_PATH = "$Root\.tools\playwright-browsers"
$env:MPLCONFIGDIR = "$Root\.cache\matplotlib"
$env:XDG_CACHE_HOME = "$Root\.cache"
$env:TEMP = "$Root\.tmp"
$env:TMP = "$Root\.tmp"
$env:FFMPEG_PATH = "$Root\.tools\ffmpeg\bin\ffmpeg.exe"
$env:FFPROBE_PATH = "$Root\.tools\ffmpeg\bin\ffprobe.exe"
$env:COMFYUI_BASE_URL = 'http://127.0.0.1:8188'
$env:MANIM_PYTHON = "$Root\.venv-manim\Scripts\python.exe"
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:GPU_MAX_CONCURRENCY = '1'
$env:MAX_JOB_BUDGET = '0'
$env:NO_PROXY = '127.0.0.1,localhost'
if ($env:PATH -notlike "*$Root\.tools\ffmpeg\bin*") {
    $env:PATH = "$Root\.tools\ffmpeg\bin;$env:PATH"
}
# Downloads on this machine normally go through the local Clash proxy.
# Uncomment when installing packages and the proxy is running on 7897:
# $env:HTTPS_PROXY = 'http://127.0.0.1:7897'
# $env:HTTP_PROXY = 'http://127.0.0.1:7897'
Write-Host "EduVideo Agent env ready: $Root"
