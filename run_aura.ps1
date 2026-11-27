param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$AuraArguments
)

$auraProjectDirectory = Split-Path -Parent $PSCommandPath
$auraPython = Join-Path $auraProjectDirectory '.venv-aura\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $auraPython)) {
    throw 'Create .venv-aura using a working Python installation; see README.md.'
}

Push-Location -LiteralPath $auraProjectDirectory
try {
    if (-not $AuraArguments) { $AuraArguments = @('--ui') }
    & $auraPython -m aura @AuraArguments
    $auraExitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $auraExitCode
