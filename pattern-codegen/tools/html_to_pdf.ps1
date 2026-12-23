param([string]$Html, [string]$Pdf)
# Word COM 导 PDF（本机 SaveAs2 会挂起，ExportAsFixedFormat 实测可用）
# 中文路径必须让本文件带 UTF-8 BOM，否则 Word 报「文档可能已损坏」
$ErrorActionPreference = 'Stop'
$w = New-Object -ComObject Word.Application
$w.Visible = $false
try {
    $d = $w.Documents.Open($Html, $false, $true)
    if (Test-Path -LiteralPath $Pdf) { Remove-Item -LiteralPath $Pdf -Force }
    $d.ExportAsFixedFormat($Pdf, 17)   # 17 = wdExportFormatPDF
    $d.Close($false)
    Write-Output ("PDF-OK " + (Get-Item -LiteralPath $Pdf).Length)
} finally {
    $w.Quit()
    [Runtime.InteropServices.Marshal]::ReleaseComObject($w) | Out-Null
}
