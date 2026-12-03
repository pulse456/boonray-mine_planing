param([Parameter(Mandatory=$true)][string]$InputDocx,[Parameter(Mandatory=$true)][string]$OutputPdf)
$ErrorActionPreference = 'Stop'
$word = $null
$document = $null
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3
    $document = $word.Documents.Open($InputDocx, $false, $true)
    $document.Repaginate()
    $document.ExportAsFixedFormat($OutputPdf, 17)
    Write-Output ('Exported ' + $OutputPdf)
} finally {
    $saveChanges = 0
    try {
        if ($null -ne $document) { $document.Close([ref]$saveChanges) }
    } finally {
        if ($null -ne $word) { $word.Quit([ref]$saveChanges) }
    }
}
