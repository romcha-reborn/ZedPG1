# Builds ZedPG1.exe with PyInstaller.
#
#   powershell -File scripts/build.ps1
#   powershell -File scripts/build.ps1 -BundleTools
#   powershell -File scripts/build.ps1 -Python "py -3.15"
#
# Without -BundleTools the executable expects UNSHP.EXE, MAKSHP.EXE, NUPLIT.EXE
# and CWSDPMI.EXE next to the game (see THIRD-PARTY-NOTICES.md). With it, the
# contents of assets/tools are embedded; only put files there that you are
# allowed to redistribute.

param(
    [switch]$BundleTools,
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    function Invoke-Python {
        param([string[]]$Interp, [string[]]$Arguments)
        $exe = $Interp[0]
        $pre = @()
        if ($Interp.Length -gt 1) { $pre = $Interp[1..($Interp.Length - 1)] }
        # PowerShell 5.1 turns native stderr into a terminating error while
        # ErrorActionPreference is Stop, which is exactly what a failed
        # "import PyInstaller" probe produces.
        $previous = $ErrorActionPreference
        $ErrorActionPreference = "SilentlyContinue"
        try {
            $null = & $exe @($pre + $Arguments) 2>&1
            return $LASTEXITCODE
        }
        finally {
            $ErrorActionPreference = $previous
        }
    }

    $candidates = @()
    if ($Python) { $candidates += , ($Python -split '\s+') }
    $candidates += , @("python")
    $candidates += , @("py", "-3")

    $chosen = $null
    foreach ($candidate in $candidates) {
        if ((Invoke-Python $candidate @("-c", "import PyInstaller")) -eq 0) {
            $chosen = $candidate
            break
        }
    }
    if (-not $chosen) {
        throw "PyInstaller is not installed for any of: $($candidates | ForEach-Object { $_ -join ' ' }) - run: pip install pyinstaller"
    }
    Write-Host ("Using: " + ($chosen -join " "))

    $arguments = @(
        "--noconfirm", "--onefile", "--windowed",
        "--name", "ZedPG1",
        "--icon", "assets/pg_editor.ico",
        "--add-data", "assets/pg_editor.ico;assets",
        "--distpath", "dist",
        "--workpath", "build",
        "tools/pgedit.py"
    )

    if ($BundleTools) {
        if (-not (Test-Path "assets/tools")) {
            throw "-BundleTools needs assets/tools with the DOS utilities."
        }
        $arguments = @("--add-data", "assets/tools;assets/tools") + $arguments
        Write-Host "Embedding assets/tools"
    }

    $code = Invoke-Python $chosen (@("-m", "PyInstaller") + $arguments)
    if ($code -ne 0) { throw "PyInstaller failed with exit code $code" }

    Write-Host ("Built: " + (Join-Path $root "dist\ZedPG1.exe"))
}
finally {
    Pop-Location
}
