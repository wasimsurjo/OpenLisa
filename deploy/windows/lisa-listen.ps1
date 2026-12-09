<#
.SYNOPSIS
    Run "Hi Lisa" in the background, and optionally start it at sign-in.

.DESCRIPTION
      start     - start the listener now (hidden, no terminal needed)
      stop      - stop it
      status    - show whether it is running
      install   - also start it automatically when you sign in
      uninstall - remove the sign-in task (and stop the listener)

    Output goes to %USERPROFILE%\.openjarvis\listen.log.

    Usage:
      powershell -ExecutionPolicy Bypass -File lisa-listen.ps1 start
#>

[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet('start', 'stop', 'status', 'install', 'uninstall')]
    [string] $Command = 'status'
)

$ErrorActionPreference = 'Stop'
$TaskName = 'LisaListen'
$Repo = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$PythonW = Join-Path $Repo '.venv\Scripts\pythonw.exe'
$PidFile = Join-Path $env:USERPROFILE '.openjarvis\listen.pid'

function Get-Listener {
    if (-not (Test-Path $PidFile)) { return $null }
    $id = [int](Get-Content $PidFile -ErrorAction SilentlyContinue)
    $p = Get-Process -Id $id -ErrorAction SilentlyContinue
    if ($p -and $p.ProcessName -like 'python*') { return $p }
    return $null
}

function Start-Listener {
    if (Get-Listener) { Write-Host 'Lisa is already listening.'; return }
    if (-not (Test-Path $PythonW)) { throw "Not found: $PythonW (run uv sync first)" }
    $env:PYTHONUTF8 = '1'
    # Reuse the Voice Studio speech voice files when HF_HOME is set for the user.
    if (-not $env:HF_HOME) {
        $hf = [Environment]::GetEnvironmentVariable('HF_HOME', 'User')
        if ($hf) { $env:HF_HOME = $hf }
    }
    Start-Process -FilePath $PythonW -ArgumentList '-m', 'openjarvis.cli', 'listen' `
        -WorkingDirectory $Repo -WindowStyle Hidden
    Write-Host 'Lisa is starting; say "Hi Lisa" in about 30 seconds.'
}

function Stop-Listener {
    $p = Get-Listener
    if ($p) { Stop-Process -Id $p.Id -Force; Write-Host 'Lisa stopped listening.' }
    else { Write-Host 'Lisa was not listening.' }
    Remove-Item $PidFile -ErrorAction SilentlyContinue
}

switch ($Command) {
    'start'  { Start-Listener }
    'stop'   { Stop-Listener }
    'status' {
        if (Get-Listener) { Write-Host 'Listening.' } else { Write-Host 'Not listening.' }
        $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if ($t) { Write-Host 'Starts at sign-in: yes' } else { Write-Host 'Starts at sign-in: no' }
    }
    'install' {
        $self = Join-Path $PSScriptRoot 'lisa-listen.ps1'
        $action = New-ScheduledTaskAction -Execute 'powershell.exe' `
            -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$self`" start"
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
        Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
            -Settings $settings -Force | Out-Null
        Write-Host 'Lisa will start listening each time you sign in.'
    }
    'uninstall' {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
        Stop-Listener
    }
}
