# =============================================================================
# 日志下载助手 — 离线部署打包脚本
# 在联网机器上运行此脚本，生成可直接复制到离线服务器的部署包
# =============================================================================

$ErrorActionPreference = "Stop"

# ── 配置 ──────────────────────────────────────────────────────────────────
$PythonVersion = "3.10.11"
$PythonInstallerUrl = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-amd64.exe"

# 脚本所在目录作为项目根目录
$ProjectRoot = $PSScriptRoot
$DeployRoot   = Join-Path $ProjectRoot "deploy_package"
$WheelsDir    = Join-Path $DeployRoot "wheels"
$AppDir       = Join-Path $DeployRoot "app"
$PythonInstaller = Join-Path $DeployRoot "python-$PythonVersion-amd64.exe"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  日志下载助手 - 离线部署打包" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# ── 0. 清理旧的打包目录 ───────────────────────────────────────────────────
if (Test-Path $DeployRoot) {
    Write-Host "[1/5] 清理旧的打包目录..." -ForegroundColor Yellow
    Remove-Item -Recurse -Force $DeployRoot
}
New-Item -ItemType Directory -Force -Path $WheelsDir | Out-Null

# ── 1. 下载 Python 安装包 ─────────────────────────────────────────────────
Write-Host "[2/5] 下载 Python $PythonVersion 安装包..." -ForegroundColor Yellow
if (Test-Path $PythonInstaller) {
    Write-Host "  Python 安装包已存在，跳过下载" -ForegroundColor Green
} else {
    try {
        Invoke-WebRequest -Uri $PythonInstallerUrl -OutFile $PythonInstaller -UseBasicParsing
        Write-Host "  Python 安装包下载完成: $PythonInstaller" -ForegroundColor Green
    } catch {
        Write-Host "  Python 下载失败: $_" -ForegroundColor Red
        Write-Host "  请手动从 https://www.python.org/downloads/ 下载并放到 $DeployRoot" -ForegroundColor Yellow
    }
}

# ── 2. 下载 pip 依赖包（wheel 文件） ────────────────────────────────────────
Write-Host "[3/5] 下载 Python 依赖包..." -ForegroundColor Yellow
$RequirementsFile = Join-Path $ProjectRoot "requirements.txt"

if (-not (Test-Path $RequirementsFile)) {
    Write-Host "  错误: 找不到 requirements.txt" -ForegroundColor Red
    exit 1
}

# 使用 py -3 确保是 Python 3
$pipCmd = "py -3 -m pip"
try {
    Invoke-Expression "$pipCmd download -r `"$RequirementsFile`" -d `"$WheelsDir`""
    Write-Host "  依赖包下载完成，共 $( (Get-ChildItem $WheelsDir -Filter *.whl).Count ) 个 wheel 文件" -ForegroundColor Green
} catch {
    Write-Host "  下载依赖失败: $_" -ForegroundColor Red
    exit 1
}

# 额外下载 pip 自身（离线安装可能需要升级 pip）
try {
    Invoke-Expression "$pipCmd download pip setuptools wheel -d `"$WheelsDir`""
} catch {
    Write-Host "  pip 自身下载失败（非致命），跳过" -ForegroundColor Yellow
}

# ── 3. 复制项目代码 ───────────────────────────────────────────────────────
Write-Host "[4/5] 复制项目代码..." -ForegroundColor Yellow

# 需要复制的文件/目录
$itemsToCopy = @(
    "requirements.txt",
    ".gitignore",
    "安装依赖.bat",
    "启动服务.bat"
)

foreach ($item in $itemsToCopy) {
    $src = Join-Path $ProjectRoot $item
    if (Test-Path $src) {
        Copy-Item -Path $src -Destination $DeployRoot -Recurse -Force
    }
}

# 复制 app 目录
$srcApp = Join-Path $ProjectRoot "app"
$dstApp = Join-Path $DeployRoot "app"
if (Test-Path $srcApp) {
    # 排除 __pycache__
    Copy-Item -Path $srcApp -Destination $DeployRoot -Recurse -Force

    # 清理 __pycache__
    Get-ChildItem -Path $DeployRoot -Filter "__pycache__" -Recurse -Directory | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Get-ChildItem -Path $DeployRoot -Filter "*.pyc" -Recurse -File | Remove-Item -Force -ErrorAction SilentlyContinue
}

# 创建 downloads 目录
New-Item -ItemType Directory -Force -Path (Join-Path $DeployRoot "downloads") | Out-Null

Write-Host "  项目代码复制完成" -ForegroundColor Green

# ── 4. 生成部署说明文件 ───────────────────────────────────────────────────
Write-Host "[5/5] 生成部署说明..." -ForegroundColor Yellow

$deployGuide = @'
# 日志下载助手 - 离线部署说明

## 文件结构
```
├── python-3.10.11-amd64.exe   ← Python 安装包
├── wheels/                     ← Python 依赖包 (无需联网安装)
├── app/                        ← 应用代码
├── downloads/                  ← 下载文件存放目录 (运行时自动生成)
├── requirements.txt            ← 依赖列表
└── 部署说明.txt
```

## 部署步骤

### 1. 安装 Python
```
python-3.10.11-amd64.exe /quiet InstallAllUsers=1 PrependPath=1
```
安装完成后 **重新打开 PowerShell** 或命令提示符。

### 2. 验证 Python 安装
```
python --version
```
应输出: Python 3.10.11

### 3. 安装依赖包 (无需联网)
```
pip install --no-index --find-links=.\wheels -r requirements.txt
```

### 4. 启动服务
```
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 5. 访问系统
浏览器打开 http://服务器IP:8000

## 设为 Windows 服务 (开机自启)
安装 NSSM 后执行:
```
nssm install LogAssistant "D:\log-assistant\python.exe" "-m uvicorn app.main:app --host 0.0.0.0 --port 8000"
nssm set LogAssistant AppDirectory "D:\log-assistant"
nssm start LogAssistant
```
NSSM 下载地址: https://nssm.cc/download

## 防火墙设置
如需局域网内其他机器访问，请确保 Windows 防火墙允许端口 8000:
```
netsh advfirewall firewall add rule name="LogAssistant" dir=in action=allow protocol=TCP localport=8000
```

## 默认配置
- 端口: 8000
- 数据库: aba.db (SQLite，自动创建)
- 下载目录: downloads/
- 并发数: 4
- 无需认证
'@

$deployGuide | Out-File -FilePath (Join-Path $DeployRoot "部署说明.txt") -Encoding UTF8
Write-Host "  部署说明已生成" -ForegroundColor Green

# ── 5. 打包为 zip ─────────────────────────────────────────────────────────
$zipPath = Join-Path $ProjectRoot "log-assistant-deploy.zip"
if (Test-Path $zipPath) {
    Remove-Item -Force $zipPath
}

Write-Host ""
Write-Host "正在打包为 zip 文件..." -ForegroundColor Yellow
try {
    Compress-Archive -Path "$DeployRoot\*" -DestinationPath $zipPath -Force
    $zipSize = [math]::Round((Get-Item $zipPath).Length / 1MB, 1)
    Write-Host "  打包完成: $zipPath ($zipSize MB)" -ForegroundColor Green
} catch {
    Write-Host "  打包失败: $_" -ForegroundColor Red
    Write-Host "  你可以手动复制 deploy_package 文件夹到离线服务器" -ForegroundColor Yellow
}

# ── 完成 ──────────────────────────────────────────────────────────────────
Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "  打包完成！" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "部署包位置:" -ForegroundColor White
Write-Host "  ZIP 文件:    $zipPath" -ForegroundColor Yellow
Write-Host "  原始目录:    $DeployRoot" -ForegroundColor Yellow
Write-Host ""
Write-Host "下一步操作:" -ForegroundColor White
Write-Host "  1. 将 log-assistant-deploy.zip 复制到离线服务器" -ForegroundColor White
Write-Host "  2. 解压到目标目录 (如 D:\log-assistant)" -ForegroundColor White
Write-Host "  3. 按照 部署说明.txt 中的步骤执行安装" -ForegroundColor White
Write-Host ""
