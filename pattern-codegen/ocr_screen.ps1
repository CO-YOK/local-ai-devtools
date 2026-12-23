param([int]$X,[int]$Y,[int]$W,[int]$H,[string]$Out,[string]$Lang="zh-Hans-CN",[string]$Shot="")
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class DpiW {
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@
[DpiW]::SetProcessDPIAware() | Out-Null
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms

$bmp = New-Object System.Drawing.Bitmap($W,$H)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($X,$Y,0,0,(New-Object System.Drawing.Size($W,$H)))
$g.Dispose()
$pngPath = [IO.Path]::Combine([IO.Path]::GetTempPath(), ("ocr_" + [Guid]::NewGuid().ToString("N") + ".png"))
if ($Shot) {
  $shotDir = [IO.Path]::GetDirectoryName($Shot)
  if ($shotDir -and (Test-Path $shotDir)) { $pngPath = $Shot }
}
$bmp.Save($pngPath,[System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine,Windows.Media,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult,Windows.Media,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.IRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function AwaitOp($op, $t) {
  $net = $asTaskGeneric.MakeGenericMethod($t)
  $task = $net.Invoke($null, @($op))
  $task.Wait()
  return $task.Result
}

$winrtLang = New-Object Windows.Globalization.Language $Lang
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($winrtLang)
if (-not $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if (-not $engine) {
  [IO.File]::WriteAllText($Out, '[]', (New-Object Text.UTF8Encoding $false))
  Write-Output "no-engine"
  exit 2
}

$file = AwaitOp ([Windows.Storage.StorageFile]::GetFileFromPathAsync($pngPath)) ([Windows.Storage.StorageFile])
$stream = AwaitOp ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = AwaitOp ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$soft = AwaitOp ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$ocr = AwaitOp ($engine.RecognizeAsync($soft)) ([Windows.Media.Ocr.OcrResult])
$rows = @()
foreach ($line in $ocr.Lines) {
  $minx = 99999999; $miny = 99999999; $maxr = 0; $maxb = 0
  foreach ($wd in $line.Words) {
    $r = $wd.BoundingRect
    if ($r.Left -lt $minx) { $minx = [int]$r.Left }
    if ($r.Top -lt $miny) { $miny = [int]$r.Top }
    if (($r.Left + $r.Width) -gt $maxr) { $maxr = [int]($r.Left + $r.Width) }
    if (($r.Top + $r.Height) -gt $maxb) { $maxb = [int]($r.Top + $r.Height) }
  }
  if ($maxr -le $minx) { continue }
  $rows += [pscustomobject]@{ t = $line.Text; x = $minx; y = $miny; w = ($maxr - $minx); h = ($maxb - $miny) }
}
$rows = @($rows | Sort-Object y, x)
$json = ConvertTo-Json $rows
[IO.File]::WriteAllText($Out, $json, (New-Object Text.UTF8Encoding $false))
if (-not $Shot -or $pngPath -ne $Shot) { Remove-Item $pngPath -ErrorAction SilentlyContinue }
Write-Output ("lines=" + $rows.Count)
