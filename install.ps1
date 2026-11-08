$ErrorActionPreference = "Stop"
$dir = $PSScriptRoot
$python = Join-Path $dir ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    uv venv -q (Join-Path $dir ".venv")
    uv pip install -q --python $python nvidia-ml-py
}
$action = New-ScheduledTaskAction -Execute $python -Argument "fan.py run" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -AtStartup
$trigger.Delay = "PT20S"
$principal = New-ScheduledTaskPrincipal -UserId "$env:COMPUTERNAME\$env:USERNAME" -LogonType S4U -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "GPU fan curve" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName "GPU fan curve"
