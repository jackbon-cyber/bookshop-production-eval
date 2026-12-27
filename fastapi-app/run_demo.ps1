# 本地演示启动脚本（零依赖：SQLite + 离线规则引擎）
# 用法：powershell -ExecutionPolicy Bypass -File run_demo.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$env:DB_ENGINE = "tortoise.backends.sqlite"
$env:DB_NAME = "data/demo.sqlite3"
$env:COVER_SOURCES = "none"          # 演示环境不联网抓封面
# 演示专用密钥：仅用于 SQLite 零依赖体验，禁止用于 MySQL 生产（settings.py 会拒绝）
$env:APP_SECRET_KEY = "demo-only-secret-key-not-for-production-2026"
$env:PYTHONIOENCODING = "utf-8"

Write-Host "启动后端 http://127.0.0.1:9090  (docs: /docs)" -ForegroundColor Green
python main.py
