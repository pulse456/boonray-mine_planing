$ErrorActionPreference='Stop'
$target='D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\SSAMBCB固定种子分工况优化_20261023\实验归档_等价缓存实现\mixed\screen.json'
while (-not (Test-Path -LiteralPath $target)) { Start-Sleep -Seconds 1 }
$runs=Get-Content -LiteralPath $target -Raw -Encoding utf8 | ConvertFrom-Json
if ($runs.runs.Count -ne 18) { throw 'Incomplete screen; do not hand off' }
$runner=Get-CimInstance Win32_Process | Where-Object {$_.Name -eq 'python.exe' -and $_.CommandLine -like '*mine_operations_v26_cached_refine_20261023\study.py all --workers 6*'}
if ($runner) {
    $children=Get-CimInstance Win32_Process | Where-Object {$_.ParentProcessId -eq $runner.ProcessId -and $_.Name -eq 'python.exe'}
    foreach ($child in $children) { Stop-Process -Id $child.ProcessId -ErrorAction SilentlyContinue }
    Stop-Process -Id $runner.ProcessId -ErrorAction SilentlyContinue
}
Write-Output 'V26 mixed screen complete and retained; handoff to exact-score memo implementation ready.'
