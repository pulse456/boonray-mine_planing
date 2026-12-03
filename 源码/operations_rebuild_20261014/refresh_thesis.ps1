param([string]$Docx,[string]$Pdf)
$ErrorActionPreference='Stop'
$thesisPath=(Resolve-Path -LiteralPath $Docx).Path
$thesisPdf=[System.IO.Path]::GetFullPath($Pdf)
$thesisWord=New-Object -ComObject Word.Application
$ownsThesisWord=($thesisWord.Documents.Count -eq 0)
try {
  foreach($openThesis in @($thesisWord.Documents)) {
    if($openThesis.FullName -eq $thesisPath){$openThesis.Close()}
  }
  $thesisDoc=$thesisWord.Documents.Open($thesisPath,$false,$false,$false)
  [void]$thesisDoc.Fields.Update()
  [void]$thesisDoc.Fields.Update()
  $thesisDoc.Repaginate()
  $thesisDoc.Save()
  $thesisDoc.ExportAsFixedFormat($thesisPdf,17)
  Write-Output ("Exported {0} pages" -f $thesisDoc.ComputeStatistics(2))
  $thesisDoc.Close()
} finally {
  if($ownsThesisWord){$thesisWord.Quit()}
}
