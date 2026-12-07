param([Parameter(Mandatory=$true)][string]$InputDocx,[Parameter(Mandatory=$true)][string]$OutputPdf)
$ErrorActionPreference='Stop'
$inputPath=[IO.Path]::GetFullPath($InputDocx)
$outputPath=[IO.Path]::GetFullPath($OutputPdf)
if(-not (Test-Path -LiteralPath $inputPath -PathType Leaf)) { throw 'Input DOCX does not exist.' }
$app=$null
$document=$null
try {
    $app=New-Object -ComObject Word.Application
    $app.Visible=$false
    $app.DisplayAlerts=0
    $document=$app.Documents.Open($inputPath,$false,$true,$false)
    $document.Repaginate()
    $pages=$document.ComputeStatistics(2)
    $document.ExportAsFixedFormat($outputPath,17)
    [PSCustomObject]@{Input=$inputPath;Output=$outputPath;Pages=$pages;Renderer='Microsoft Word PDF export'} | ConvertTo-Json
} finally {
    $doNotSave=0
    if($null -ne $document) {
        try { $document.Close([ref]$doNotSave) }
        finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($document) }
    }
    if($null -ne $app) {
        try { $app.Quit([ref]$doNotSave) }
        finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($app) }
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
