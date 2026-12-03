# Parameter selection remains six-worker validation. Only formal run parallelism changes.
$ErrorActionPreference='Stop'
$archive='D:\论文电动汽车电池管理\论文电动汽车电池管理\大论文\SSAMBCB固定种子分工况优化_20261023\实验归档_精确记忆实现'
$entry='D:\boonray_codex_worktrees\5931\boonray\mine_operations_v27_memo_refine_20261023\study.py'
$mixed=Join-Path $archive 'mixed\selection.json'
$spoil=Join-Path $archive 'spoil\selection.json'
while (-not ((Test-Path -LiteralPath $mixed) -and (Test-Path -LiteralPath $spoil))) { Start-Sleep -Seconds 1 }
foreach ($file in @($mixed,$spoil)) {
    $selected=Get-Content -LiteralPath $file -Raw -Encoding utf8 | ConvertFrom-Json
    if ($selected.test_results_used -ne $false) { throw 'Selection used fixed-test results; stop' }
}
$runner=Get-CimInstance Win32_Process | Where-Object {$_.Name -eq 'python.exe' -and $_.CommandLine -like '*mine_operations_v27_memo_refine_20261023\study.py all --workers 6*'}
if ($runner) {
    $children=Get-CimInstance Win32_Process | Where-Object {$_.ParentProcessId -eq $runner.ProcessId -and $_.Name -eq 'python.exe'}
    foreach ($child in $children) { Stop-Process -Id $child.ProcessId -ErrorAction SilentlyContinue }
    Stop-Process -Id $runner.ProcessId -ErrorAction SilentlyContinue
}
@{formal_workers=10;validation_workers=6;fixed_seeds_unchanged=$true;new_algorithm_evaluation_budget_unchanged=$true;baseline_runs=0} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $archive 'parallelism.json') -Encoding utf8
$env:PYTHONIOENCODING='utf-8'
Write-Output 'Both parameter selections frozen. Starting only the new-method fixed20 runs with ten workers; no new trials.'
& py -3.12 $entry formal --workers 10
if ($LASTEXITCODE -ne 0) { throw 'Formal stage failed; preserve outputs and diagnose' }
