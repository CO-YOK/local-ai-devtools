param([string]$Target, [switch]$Rollback)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
function Digest($file) {
    if ([IO.File]::Exists($file)) {
        $sha = [Security.Cryptography.SHA256]::Create()
        try { return [BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($file))).Replace("-", "") }
        finally { $sha.Dispose() }
    }
    return 'missing'
}
function SafePath($base, $name) {
    $p = $base
    foreach ($part in ($name -split '[\\/]')) {
        if ($part -in @('', '.', '..') -or $part.Contains(':')) { throw "清单路径异常：$name" }
        $p = Join-Path $p $part
        if ((Test-Path -LiteralPath $p) -and ((Get-Item -Force -LiteralPath $p).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "跳过链接目录或文件，请检查 $p"
        }
    }
    return $p
}
function PutFile($source, $dst, $expected) {
    if ($expected -eq 'missing') {
        if ([IO.File]::Exists($dst)) { [IO.File]::Delete($dst) }
        return
    }
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dst)) | Out-Null
    $tmp = $dst + '.' + [guid]::NewGuid().ToString('N') + '.tmp'
    try {
        [IO.File]::Copy($source,$tmp)
        if ((Digest $tmp) -ne $expected) { throw "文件校验失败：$source" }
        if ([IO.File]::Exists($dst)) { [IO.File]::Replace($tmp,$dst,$tmp+'.old') }
        else { [IO.File]::Move($tmp,$dst) }
    } finally {
        foreach ($file in @($tmp, ($tmp+'.old'))) {
            if ([IO.File]::Exists($file)) { [IO.File]::Delete($file) }
        }
    }
}
function RestoreFiles($items) {
    foreach ($item in $items) {
        $dst = SafePath $Target $item.path
        if ((Digest $dst) -eq $item.before) { continue }
        PutFile (SafePath $backup $item.path) $dst $item.before
    }
}
$manifest = Join-Path $here 'manifest.json'
if ((Digest $manifest) -ne '@@HASH@@') { throw '清单损坏，请重新完整解压。' }
$man = Get-Content -LiteralPath $manifest -Raw -Encoding UTF8 | ConvertFrom-Json
if (!$Target) {
    $parent = Split-Path -Parent $here
    if (Test-Path -LiteralPath (Join-Path $parent 'server.py')) { $Target = $parent }
    else { $Target = (Read-Host '请粘贴旧版文件夹路径（包含 server.py 和 ai），然后按回车').Trim().Trim('"') }
}
if (!$Target) { throw '未选择旧版目录。' }
$Target = (Get-Item -LiteralPath $Target).FullName.TrimEnd('\')
if (Test-Path -LiteralPath (Join-Path $Target 'pattern-codegen\server.py')) { $Target = Join-Path $Target 'pattern-codegen' }
foreach ($name in @('server.py','ai浮窗.pyw','ai')) {
    if (!(Test-Path -LiteralPath (Join-Path $Target $name))) { throw "所选目录缺少 $name，请选择原安装目录。" }
}
$running = Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" | Where-Object {
    ($_.CommandLine -match '(server\.py|ai浮窗\.pyw|启动后端\.py|offline_app\.py)') -and
    (($_.ExecutablePath -and $_.ExecutablePath.StartsWith($Target+'\',[StringComparison]::OrdinalIgnoreCase)) -or
     ($_.CommandLine -and $_.CommandLine.IndexOf($Target+'\',[StringComparison]::OrdinalIgnoreCase) -ge 0))
}
if ($running) { throw "请先退出该目录的浮窗和后端，再运行。进程号 $($running.ProcessId -join ', ')" }
$ver = $man.version
$old = '未知'
if (Test-Path -LiteralPath "$Target\VERSION.txt") { $old = Get-Content -LiteralPath "$Target\VERSION.txt" -Encoding UTF8 -TotalCount 1 }
Write-Host "安装位置 $Target  当前版本 $old"
$root = SafePath $Target '_patch_backup'
$tag = (Digest $manifest).Substring(0,12)
$known = @{}
foreach ($e in $man.files) { $known[$e.path] = $e.sha256 }
if ($Rollback) {
    $last = Get-ChildItem -LiteralPath $root -Directory -Filter "*-$tag" | Sort-Object Name -Descending |
        Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'changes.json') } | Select-Object -First 1
    if (!$last) { throw '没有本补丁可回退的备份。' }
    $backup = SafePath $root $last.Name
    $items = Get-Content -LiteralPath "$backup\changes.json" -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($item in $items) {
        if (!$known.ContainsKey($item.path)) { throw '备份清单不匹配。' }
        $hash = Digest (SafePath $Target $item.path)
        if ($hash -ne $known[$item.path] -and $hash -ne $item.before) { throw "更新后文件被修改，已停止以保护您的改动：$($item.path)" }
        if ((Digest (SafePath $backup $item.path)) -ne $item.before) { throw "旧文件备份校验失败：$($item.path)" }
    }
    RestoreFiles $items
    Rename-Item -LiteralPath "$backup\changes.json" -NewName 'restored.json'
    Write-Host '已还原本次更新前的程序文件。' -ForegroundColor Green
    exit 0
}
if ($old -match '^v\d+\.\d+(\.\d+)?$' -and [version]$old.Substring(1) -gt [version]$ver.Substring(1)) { throw '已安装更高版本，不执行降级。' }
$items = @()
foreach ($e in $man.files) {
    $src = SafePath "$here\files" $e.path
    if ((Digest $src) -ne $e.sha256) { throw "补丁缺失或损坏：$($e.path)，请重新解压。" }
    $dst = SafePath $Target $e.path
    if ([IO.Directory]::Exists($dst)) { throw "目标文件被目录占用：$dst" }
    $hash = Digest $dst
    if ($hash -ne $e.sha256) { $items += [pscustomobject]@{path=$e.path;before=$hash} }
}
if (!$items.Count) { Write-Host "已是最新版本 $ver，无需重复更新。" -ForegroundColor Green; exit 0 }
$backup = Join-Path $root ((Get-Date -Format 'yyyyMMdd-HHmmss-fff')+'-'+$tag)
[IO.Directory]::CreateDirectory($backup) | Out-Null
foreach ($item in $items) {
    if ($item.before -ne 'missing') { PutFile (Join-Path $Target $item.path) (Join-Path $backup $item.path) $item.before }
}
ConvertTo-Json -InputObject $items | Set-Content -LiteralPath "$backup\changes.json" -Encoding UTF8
try {
    foreach ($item in $items) {
        PutFile (Join-Path "$here\files" $item.path) (Join-Path $Target $item.path) $known[$item.path]
    }
    foreach ($e in $man.files) {
        if ((Digest (Join-Path $Target $e.path)) -ne $e.sha256) { throw "安装后校验失败：$($e.path)" }
    }
} catch {
    Write-Warning "更新中断，尝试还原。备份在 $backup"
    RestoreFiles $items
    Rename-Item -LiteralPath "$backup\changes.json" -NewName 'restored.json'
    throw
}
Write-Host "已升级到 $ver，更新 $($items.Count) 个文件，校验通过。模型、环境和配置均已保留。" -ForegroundColor Green
Write-Host "备份位置 $backup"
