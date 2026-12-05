# DoubleRead v4r_replacement batch (PowerShell version of script.sh, same steps).
#   .\run.ps1 test [version] [composer] [set]   # 1 task (D01; B04 with set b), writes the full trace
#   .\run.ps1 ten  [version] [composer]   # first 10 of the 30 tasks
#   .\run.ps1 full [version] [composer]   # 30 tasks
# composer: sonnet (default), opus, or a Modal Model API: qwen | kimi | glm (needs MODAL_* in .env).
# Estimates for v4k_kit: sonnet test ~$0.70 / ten ~$7 / full ~$21; opus x2; qwen ~$1.30 / ~$13 / ~$38 (Modal credits).
#   .\run.ps1 dry  [version]   # estimate only
# version: v4k_kit (default: shape-kit build + evaluate tools) or v4r_replacement (scene JSON + render tool).
param([string]$Mode = "test", [string]$Ver = "v4k_kit", [string]$Composer = "sonnet", [string]$Set = "dataset")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$PY = if (Test-Path .venv\Scripts\python.exe) { ".venv\Scripts\python.exe" } else { "python" }
if (-not (Test-Path node_modules\@napi-rs\canvas)) { npm install }
$hasShapely = $true; try { & $PY -c "import shapely" 2>$null; if ($LASTEXITCODE) { $hasShapely = $false } } catch { $hasShapely = $false }
if (-not $hasShapely) { $ErrorActionPreference = "Continue"; & $PY -m pip install -r requirements.txt; $ErrorActionPreference = "Stop" }  # pip writes notices to stderr (PS 5.1 would stop)
if ($Set -eq "b") { $Test = "B04"; $Tasks = "fixtures\tasks_replacement30.json" } else { $Test = "D01"; $Tasks = "fixtures\tasks_dataset30.json" }
$Review = @(); if (Test-Path ..\backend.py) { $Review = @("--review-app", "..") } elseif (Test-Path ..\eval-notebook) { $Review = @("--review-app", "..\eval-notebook") }
switch ($Mode) {
  "test" { $Sel = @("--briefs", $Test); $Cap = 2; $Run = "$Ver-$($Composer -replace '^claude-','')-$Set-test" }
  "ten" { $Sel = @("--tasks", $Tasks, "--limit", "10"); $Cap = 10; $Run = "$Ver-$($Composer -replace '^claude-','')-$Set-10" }
  { $_ -in "full", "dry" } { $Sel = @("--tasks", $Tasks); $Cap = 28; $Run = "$Ver-$($Composer -replace '^claude-','')-$Set-30" }
  default { Write-Host "usage: .\run.ps1 [test|ten|full|dry] [version] [composer] [dataset|b]"; exit 2 }
}
if ($Composer -notlike "*sonnet*") { $Cap = $Cap * 2 }  # Opus / Qwen on Modal cost ~2x Sonnet here
$Args0 = @("--version", $Ver, "--composer", $Composer, "--brief-set", $Set) + $Sel + @("--samples", "1", "--max-usd", "$Cap", "--run", $Run, "--workers", "3")
function Py { & $PY @args; if ($LASTEXITCODE) { throw "python failed: $args" } }
Write-Host "== estimate"; Py generate.py @Args0 --dry
if ($Mode -eq "dry") { exit 0 }
Write-Host "== run (cap `$$Cap)"; Py generate.py @Args0 @Review
$Out = "runs\$Run"
Write-Host "== bundle + split"
Py drbundle.py bundle $Out -o "bundles\$Run.zip"
if ($Mode -ne "test") { Py drbundle.py split "bundles\$Run.zip" --seed 7 --ratios 0.2,0.4,0.4 @Review }
Write-Host "== viewer"; Py make_trace_viewer.py "$Out\agent_traces.jsonl" -o "$Out\trace_viewer.html"
if ($Mode -eq "test") {
  Py -c "import json,sys;t=json.loads(open(sys.argv[1],encoding='utf-8').readline());open(sys.argv[2],'w',encoding='utf-8').write(json.dumps(t,indent=1));print(json.dumps(t['grader'],indent=1))" "$Out\agent_traces.jsonl" "$Out\trace_$Test.json"
  Write-Host "full trace: $Out\trace_$Test.json   viewer: $Out\trace_viewer.html"
}
