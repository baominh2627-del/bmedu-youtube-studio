param(
    [ValidateSet("install", "remove", "status")]
    [string]$Action = "install",
    [int]$IntervalMinutes = 30
)

$TaskName = "BMEducation_YouTube_AutoUploader"
$ProjectDir = Split-Path -Parent $PSScriptRoot
$BatPath = Join-Path $PSScriptRoot "run_auto_upload.bat"

if ($Action -eq "remove") {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Da go bo lich tu dong '$TaskName'." -ForegroundColor Yellow
    exit 0
}

if ($Action -eq "status") {
    Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue | Format-List TaskName, State, Description
    exit 0
}

$TaskAction = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$BatPath`"" -WorkingDirectory $ProjectDir
$TaskTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) `
    -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) `
    -RepetitionDuration (New-TimeSpan -Days 3650)
$TaskSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $TaskName `
    -Action $TaskAction `
    -Trigger $TaskTrigger `
    -Settings $TaskSettings `
    -Description "Tu dong quet Google Drive, tao Anh bia + Mo ta BM Education va dang len YouTube" `
    -Force | Out-Null

Write-Host "Da cai dat thanh cong Task Scheduler '$TaskName' (chay dinh ky moi $IntervalMinutes phut)!" -ForegroundColor Green
