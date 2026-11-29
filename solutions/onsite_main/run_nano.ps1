param([string[]]$Pair = @(), [int]$Rounds = 3)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$secureKey = Get-Content -LiteralPath (Join-Path $repo '.secrets/nanogpt-api-key.dpapi') -Raw | ConvertTo-SecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
try {
    $env:LLM_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    $arguments = @('-X', 'utf8', (Join-Path $PSScriptRoot 'run.py'), '--rounds', "$Rounds")
    if ($Pair.Count) { $arguments += '--pair'; $arguments += $Pair }
    & python @arguments
    exit $LASTEXITCODE
} finally {
    Remove-Item Env:LLM_API_KEY -ErrorAction SilentlyContinue
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}
