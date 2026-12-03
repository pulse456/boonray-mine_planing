param([string]$SourceDocx,[string]$TargetPdf)
$ErrorActionPreference='Stop'
$wordApp=$null
$document=$null
try {
    $wordApp=New-Object -ComObject Word.Application
    $wordApp.Visible=$false
    $wordApp.DisplayAlerts=0
    $document=$wordApp.Documents.Open($SourceDocx,$false,$true,$false)
    $document.Repaginate()
    $document.ExportAsFixedFormat($TargetPdf,17,$false)
    Write-Output ('pages='+$document.ComputeStatistics(2))
} finally {
    if ($null -ne $document) {$document.Close($false);[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($document)}
    if ($null -ne $wordApp) {$wordApp.Quit();[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($wordApp)}
}
