param(
    [string]$CommitMessage = "Update Santa 2026 notebook and pipeline",
    [ValidateSet("smoke_20", "single_1", "full_1000")]
    [string]$RunMode = "smoke_20",
    [string]$TargetPid = "",
    [ValidateSet("A_B_C_D_E", "E_ONLY")]
    [string]$ExpMode = "A_B_C_D_E",
    [string]$PuzzlesCsv = "data/puzzles.csv",
    [switch]$DispatchOnly
)

$ErrorActionPreference = "Stop"

# Ensure origin points to https://github.com/SKY-AK05/SANTA.git
$remoteUrl = git remote get-url origin 2>$null
if ($remoteUrl -ne "https://github.com/SKY-AK05/SANTA.git") {
    Write-Host "Setting origin remote to https://github.com/SKY-AK05/SANTA.git"
    git remote set-url origin https://github.com/SKY-AK05/SANTA.git
}

if (-not $DispatchOnly) {
    git add "santa-2026-arithmetic-program-optimization-engin (6).ipynb" "scripts/run_notebook.py" "scripts/deploy_and_run.ps1" ".github/workflows/run-notebook.yml"
    $staged = git diff --cached --name-only
    if ($staged) {
        git commit -m $CommitMessage
        git push origin main
        Write-Host "Pushed to https://github.com/SKY-AK05/SANTA.git (main) -> GitHub Actions workflow triggered."
    } else {
        Write-Host "No changes staged to commit."
    }
}

# Optional direct workflow_dispatch via GitHub REST API if GITHUB_TOKEN is set
if ($env:GITHUB_TOKEN) {
    $body = @{
        ref = "main"
        inputs = @{
            run_mode = $RunMode
            target_pid = $TargetPid
            exp_mode = $ExpMode
            puzzles_csv = $PuzzlesCsv
        }
    } | ConvertTo-Json -Depth 4
    $headers = @{
        Authorization = "Bearer $($env:GITHUB_TOKEN)"
        Accept = "application/vnd.github+json"
        "X-GitHub-Api-Version" = "2022-11-28"
    }
    Invoke-RestMethod -Method Post -Uri "https://api.github.com/repos/SKY-AK05/SANTA/actions/workflows/run-notebook.yml/dispatches" -Headers $headers -Body $body -ContentType "application/json"
    Write-Host "Dispatched run-notebook.yml ($RunMode | $ExpMode | $PuzzlesCsv | target=$TargetPid)."
}

Write-Host "Monitor runs at: https://github.com/SKY-AK05/SANTA/actions"
