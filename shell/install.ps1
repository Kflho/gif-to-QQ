<#
    gif-to-QQ 注册脚本：把 `giftoqq` / `gtq` 装成终端命令

    默认行为（在仓库根目录里跑）：
      powershell -ExecutionPolicy Bypass -File shell\install.ps1

      - 用仓库根目录当项目目录
      - 找 Python：优先仓库内 .venv，其次上一级目录的 .venv，最后 PATH 里的 python
      - 把 giftoqq-impl.ps1 里的两个路径占位符替换成真实路径，写到安装目录
      - 复制 giftoqq.cmd / gtq.cmd 到同一个安装目录
      - 把安装目录加进「用户 PATH」（已存在就不重复加）
      - 自检一遍

    可选参数：
      -Project <仓库根>   显式指定项目目录
      -Python <解释器>    显式指定 Python
      -Bin <目录>         改安装目录（默认 %LOCALAPPDATA%\Programs\bin）
      -NoPath             只装文件，不动 PATH
#>

param(
    [string]$Project = '',
    [string]$Python = '',
    [string]$Bin = '',
    [switch]$NoPath
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8

function Fail([string]$Message) {
    Write-Host ''
    Write-Host "✗ $Message" -ForegroundColor Red
    exit 1
}

$ShellDir = $PSScriptRoot

# ---------- 项目目录 ----------
if (-not $Project) {
    $Project = Split-Path -Parent $ShellDir
}
if (-not (Test-Path -LiteralPath (Join-Path $Project 'gifkit\cli.py'))) {
    Fail "在 $Project 里没找到 gifkit\cli.py。请用 -Project 指定仓库根目录。"
}
$Project = (Resolve-Path -LiteralPath $Project).Path

# ---------- Python ----------
if (-not $Python) {
    $candidates = @(
        (Join-Path $Project '.venv\Scripts\python.exe'),
        (Join-Path (Split-Path -Parent $Project) '.venv\Scripts\python.exe')
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { $Python = $candidate; break }
    }
}
if (-not $Python) {
    $found = Get-Command python -ErrorAction SilentlyContinue
    if ($found) { $Python = $found.Source }
}
if (-not $Python -or -not (Test-Path -LiteralPath $Python)) {
    Fail "找不到 Python。请用 -Python 指定解释器路径。"
}

Push-Location $Project
try {
    $probe = & $Python -c "import sys, PIL, gifkit.cli; print(sys.version.split()[0])" 2>&1
    $probeCode = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($probeCode -ne 0) {
    Write-Host ($probe | Out-String) -ForegroundColor DarkGray
    Fail "这个 Python 跑不起来（缺 Pillow，或者包里找不到 gifkit）。先 pip install pillow。"
}
$pythonVersion = [string]($probe | Select-Object -Last 1)

# ---------- 安装目录 ----------
if (-not $Bin) {
    $Bin = Join-Path $env:LOCALAPPDATA 'Programs\bin'
}
if (-not (Test-Path -LiteralPath $Bin)) {
    New-Item -ItemType Directory -Path $Bin -Force | Out-Null
}
$Bin = (Resolve-Path -LiteralPath $Bin).Path

# ---------- 渲染并落盘 ----------
$templatePath = Join-Path $ShellDir 'giftoqq-impl.ps1'
$template = Get-Content -LiteralPath $templatePath -Raw -Encoding UTF8
if ($template -notmatch '__PROJECT_DIR__' -or $template -notmatch '__PYTHON__') {
    Fail "模板 $templatePath 里缺少 __PROJECT_DIR__ / __PYTHON__ 占位符，仓库文件可能被改坏了。"
}

$rendered = $template.Replace('__PROJECT_DIR__', $Project.Replace("'", "''"))
$rendered = $rendered.Replace('__PYTHON__', $Python.Replace("'", "''"))

$implPath = Join-Path $Bin 'giftoqq-impl.ps1'
[System.IO.File]::WriteAllText($implPath, $rendered, (New-Object System.Text.UTF8Encoding($true)))

Copy-Item -LiteralPath (Join-Path $ShellDir 'giftoqq.cmd') -Destination $Bin -Force
Copy-Item -LiteralPath (Join-Path $ShellDir 'gtq.cmd') -Destination $Bin -Force

# ---------- PATH ----------
$pathState = '已经在用户 PATH 里'
if (-not $NoPath) {
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    $entries = @()
    if ($userPath) { $entries = @($userPath -split ';' | Where-Object { $_ }) }

    $hit = $false
    foreach ($entry in $entries) {
        if ($entry.TrimEnd('\') -ieq $Bin.TrimEnd('\')) { $hit = $true; break }
    }

    if (-not $hit) {
        $merged = (@($entries) + $Bin) -join ';'
        [Environment]::SetEnvironmentVariable('Path', $merged, 'User')
        $pathState = '已加进用户 PATH（新开终端才生效）'
    }
} else {
    $pathState = '按 -NoPath 跳过；需要自己把安装目录加进 PATH'
}

# ---------- gifsicle ----------
$gifsicleLocal = Join-Path $Project 'bin\imports\gifsicle\gifsicle.exe'
$gifsicleOk = (Test-Path -LiteralPath $gifsicleLocal) -or [bool](Get-Command gifsicle -ErrorAction SilentlyContinue)

# ---------- 自检 ----------
$smokePath = Join-Path $Bin 'giftoqq.cmd'
$env:Path = "$Bin;$env:Path"
$null = & $smokePath -h 2>&1
$smokeCode = $LASTEXITCODE

# ---------- 汇报 ----------
$leftover = Select-String -LiteralPath $implPath -Pattern '__PROJECT_DIR__|__PYTHON__' -Quiet
if ($leftover) { Fail "渲染后仍有占位符残留：$implPath" }

Write-Host ''
Write-Host 'giftoqq / gtq 已就位' -ForegroundColor Green
Write-Host ("  项目目录 : {0}" -f $Project)
Write-Host ("  Python   : {0}（{1}）" -f $Python, $pythonVersion)
Write-Host ("  安装目录 : {0}" -f $Bin)
Write-Host ("  PATH     : {0}" -f $pathState)
if ($gifsicleOk) {
    if (Test-Path -LiteralPath $gifsicleLocal) {
        Write-Host ("  gifsicle : {0}" -f $gifsicleLocal)
    } else {
        Write-Host '  gifsicle : 来自 PATH'
    }
} else {
    Write-Host '  gifsicle : 没找到（只有「超体积重编码」需要它）' -ForegroundColor Yellow
    Write-Host '             下载 https://github.com/kohler/gifsicle/releases 后放到 bin\imports\gifsicle\' -ForegroundColor Yellow
}
if ($smokeCode -eq 0) {
    Write-Host '  自检     : giftoqq -h 通过' -ForegroundColor Green
} else {
    Write-Host ("  自检     : 退出码 {0}，直接跑一下 giftoqq -h 看看" -f $smokeCode) -ForegroundColor Yellow
}
Write-Host ''
Write-Host '下一步：新开一个终端窗口（PATH 才会读到），然后试：' -ForegroundColor Cyan
Write-Host '  gtq -h'
Write-Host '  gtq "D:\data\online\pictures\表情包\动图" -n'
exit 0
