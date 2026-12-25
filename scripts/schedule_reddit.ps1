# Run once as the signed-in user. No elevated rights or saved password needed.
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$python = (Resolve-Path -LiteralPath (Join-Path $project '.venv\Scripts\pythonw.exe')).Path
$action = New-ScheduledTaskAction -Execute $python -Argument 'observatory.py social reddit' -WorkingDirectory $project
$trigger = New-ScheduledTaskTrigger -Daily -At '3:30 PM'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 30) -ExecutionTimeLimit (New-TimeSpan -Minutes 25)
$principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Microcap Observatory Reddit' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Collect five daily ApeWisdom feeds and update exports\reddit_daily for Claude.'
