<#
    giftoqq（缩写 gtq）—— 把一目录的 GIF 统一延时、卡到体积上限、合并重复帧与循环接缝

    用法：
      giftoqq <目录>                    先出计划，回车确认后执行，最后自动验收
      giftoqq <目录> -n                 只看计划，不动文件
      giftoqq <目录> -y                 不确认，直接执行
      giftoqq <目录> --limit 1900000    体积上限（字节，默认 2000000）
      giftoqq <目录> --max-width 1200   额外宽度上限（不放大）
      giftoqq <目录> --backup <目录>    处理前把原件备份到这里
      giftoqq plan|run|verify|dups ...  这几个词开头的参数原样转给底层子命令
      giftoqq -h                        看这份帮助

    底层是 D:\data\local\software\programming\Python\projects\py_01 里的 gifkit 包，
    这里只负责：找 Python、切目录、传参数、串起 plan -> run -> verify。
#>

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = 'utf-8'

$Project = '__PROJECT_DIR__'
$Python  = '__PYTHON__'

function Write-Usage {
    Write-Host ''
    Write-Host 'giftoqq（缩写 gtq）—— 批量统一 GIF 帧延时 + 卡到体积上限 + 合并重复帧/循环接缝'
    Write-Host ''
    Write-Host '  giftoqq <目录>                    先出计划，确认后执行，最后自动验收'
    Write-Host '  giftoqq <目录> -n                 只看计划（dry run）'
    Write-Host '  giftoqq <目录> -y                 跳过回车确认'
    Write-Host '  giftoqq <目录> --limit 1900000    体积上限，单位字节（默认 2000000）'
    Write-Host '  giftoqq <目录> --max-width 1200   额外宽度上限（只降不升）'
    Write-Host '  giftoqq <目录> --backup <目录>    处理前备份原件（验收时还能比画质/时长）'
    Write-Host '  giftoqq plan|run|verify|dups ...  以这几个词开头时，参数原样转给底层子命令'
    Write-Host '  giftoqq -h                        帮助'
    Write-Host ''
    Write-Host '例子：'
    Write-Host '  giftoqq "D:\data\online\pictures\表情包\动图"'
    Write-Host '  gtq "D:\data\online\pictures\表情包\动图" -n'
    Write-Host '  giftoqq plan "D:\data\online\pictures\表情包\动图"'
    Write-Host ''
}

function Show-Step([string]$Text) {
    Write-Host ''
    Write-Host "== $Text ==" -ForegroundColor Cyan
}

function Run-Gifkit {
    param([string[]]$GkArgs)
    Push-Location $Project
    try {
        & $Python -m gifkit @GkArgs | Out-Host
        $code = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    return $code
}

$argv = @($args)

if ($argv.Count -eq 0) { Write-Usage; exit 0 }
if ($argv[0] -eq '-h' -or $argv[0] -eq '--help' -or $argv[0] -eq '/?') { Write-Usage; exit 0 }

if (-not (Test-Path -LiteralPath $Python)) {
    Write-Host "找不到 Python：$Python" -ForegroundColor Red
    Write-Host '虚拟环境被删或挪了位置，重建后再用。' -ForegroundColor Yellow
    exit 2
}
if (-not (Test-Path -LiteralPath $Project)) {
    Write-Host "找不到项目目录：$Project" -ForegroundColor Red
    exit 2
}

# 以子命令开头：把首个"存在的目录"补成 --root，其余原样透传
$known = @('plan', 'run', 'verify', 'dups')
if ($known -contains $argv[0]) {
    $sub = [string]$argv[0]
    $rest = @()
    if ($argv.Count -gt 1) { $rest = @($argv[1..($argv.Count - 1)]) }

    $hasRoot = $false
    foreach ($item in $rest) { if ([string]$item -eq '--root') { $hasRoot = $true } }

    if (-not $hasRoot) {
        for ($k = 0; $k -lt $rest.Count; $k++) {
            $cand = [string]$rest[$k]
            if ($cand.StartsWith('-')) { continue }
            if (-not (Test-Path -LiteralPath $cand -PathType Container)) { continue }

            $before = @()
            if ($k -gt 0) { $before = @($rest[0..($k - 1)]) }
            $after = @()
            if ($k -lt $rest.Count - 1) { $after = @($rest[($k + 1)..($rest.Count - 1)]) }
            $rest = $before + @('--root', $cand) + $after
            break
        }
    }

    exit (Run-Gifkit (@($sub) + $rest))
}

# 否则：一个目录 + 若干开关
$Root = $null
$Dry = $false
$AssumeYes = $false
$Limit = 2000000
$MaxWidth = 0
$Backup = ''

for ($i = 0; $i -lt $argv.Count; $i++) {
    $arg = [string]$argv[$i]

    if ($arg -match '^(-n|--dry|--plan)$') {
        $Dry = $true
    }
    elseif ($arg -match '^(-y|--yes)$') {
        $AssumeYes = $true
    }
    elseif ($arg -match '^(--limit)$') {
        $i++
        if ($i -ge $argv.Count) { Write-Host '--limit 后面要跟字节数' -ForegroundColor Red; exit 2 }
        $Limit = [int]$argv[$i]
    }
    elseif ($arg -match '^(--max-width)$') {
        $i++
        if ($i -ge $argv.Count) { Write-Host '--max-width 后面要跟像素数' -ForegroundColor Red; exit 2 }
        $MaxWidth = [int]$argv[$i]
    }
    elseif ($arg -match '^(--backup)$') {
        $i++
        if ($i -ge $argv.Count) { Write-Host '--backup 后面要跟目录' -ForegroundColor Red; exit 2 }
        $Backup = [string]$argv[$i]
    }
    elseif ($arg.StartsWith('-')) {
        Write-Host "不认识的参数：$arg（giftoqq -h 看用法）" -ForegroundColor Red
        exit 2
    }
    else {
        if ($null -ne $Root) {
            Write-Host "一次只处理一个目录，已经给了：$Root" -ForegroundColor Red
            exit 2
        }
        $Root = $arg
    }
}

if ([string]::IsNullOrWhiteSpace($Root)) {
    Write-Host '要给一个目录，例如：giftoqq "D:\data\online\pictures\表情包\动图"' -ForegroundColor Red
    exit 2
}
if (-not (Test-Path -LiteralPath $Root -PathType Container)) {
    Write-Host "目录不存在：$Root" -ForegroundColor Red
    exit 2
}

$Root = (Resolve-Path -LiteralPath $Root).Path
$gifs = @(Get-ChildItem -LiteralPath $Root -Recurse -File -Filter *.gif)
if ($gifs.Count -eq 0) {
    Write-Host "这个目录（含子目录）里没有 .gif：$Root" -ForegroundColor Yellow
    exit 0
}

$common = @('--root', $Root, '--limit', "$Limit")
if ($MaxWidth -gt 0) { $common += @('--max-width', "$MaxWidth") }

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$reportDir = Join-Path $Project 'data'
if (-not (Test-Path -LiteralPath $reportDir)) {
    New-Item -ItemType Directory -Path $reportDir -Force | Out-Null
}
$reportFile = Join-Path $reportDir "report_$stamp.json"
$verifyFile = Join-Path $reportDir "verify_$stamp.json"

Write-Host ("目录 : {0}" -f $Root)
Write-Host ("文件 : {0} 个 .gif" -f $gifs.Count)
Write-Host ("上限 : {0:N0} 字节（约 {1:N2} MB）" -f $Limit, ($Limit / 1e6))
if ($Backup) { Write-Host ("备份 : {0}" -f $Backup) }

Show-Step '1/3 计划（每个文件会怎么处理）'
$code = Run-Gifkit (@('plan') + $common)
if ($code -ne 0) { Write-Host '计划阶段就失败了，先停下' -ForegroundColor Red; exit $code }

if ($Dry) {
    Write-Host ''
    Write-Host '只出计划，没动任何文件（去掉 -n 就会执行）' -ForegroundColor DarkGray
    exit 0
}

if (-not $AssumeYes) {
    Write-Host ''
    Write-Host '接下来会原地改写上面列出的文件。' -ForegroundColor Yellow
    $answer = Read-Host '回车开始，输入 n 放弃'
    if ($answer -match '^(n|no)$') {
        Write-Host '已取消，什么都没动。'
        exit 0
    }
}

$runArgs = @('run') + $common + @('--report', $reportFile)
if ($Backup) { $runArgs += @('--backup', $Backup) }

Show-Step '2/3 执行'
$code = Run-Gifkit $runArgs
if ($code -ne 0) { Write-Host '执行中断，看上面的输出' -ForegroundColor Red; exit $code }

$verifyArgs = @('verify') + $common + @('--report', $verifyFile)
if ($Backup) { $verifyArgs += @('--backup', $Backup) }

Show-Step '3/3 验收（体积、延时、帧数、循环、画质）'
$code = Run-Gifkit $verifyArgs

Write-Host ''
if ($code -eq 0) {
    Write-Host ("记录：data\report_{0}.json、data\verify_{0}.json" -f $stamp) -ForegroundColor Green
    if (-not $Backup) {
        Write-Host '（这次没给 --backup，跳过"帧数/总时长/逐帧误差"这几项对比）' -ForegroundColor DarkGray
    }
} else {
    Write-Host ("有文件没过验收，明细见 data\verify_{0}.json" -f $stamp) -ForegroundColor Yellow
}
exit $code
