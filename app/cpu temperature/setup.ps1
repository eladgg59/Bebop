# Installs, or with -Remove takes away, what Bebop needs to show the processor's temperature.
# Everything comes from the makers' own GitHub pages, and each file must match the SHA-256 that Microsoft's winget catalogue lists for it.
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$task = 'Bebop CPU temperature'
$dir = Join-Path $env:ProgramFiles 'Bebop CPU temperature'    # only an administrator can change files here
$log = Join-Path $PSScriptRoot 'setup log.txt'
$monitor = @{ url = 'https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/download/v0.9.6/LibreHardwareMonitor.zip'
              sha = '086D9F1B5A99E643EDC2CFAAAC16051685B551E4C5AC0B32A57C58C0E529C001' }
$driver = @{ url = 'https://github.com/namazso/PawnIO.Setup/releases/download/2.2.0/PawnIO_setup.exe'
             sha = '1F519A22E47187F70A1379A48CA604981C4FCF694F4E65B734AAA74A9FBA3032' }

function Say([string]$t) { Write-Host $t; Add-Content -LiteralPath $log -Value ("{0:HH:mm:ss} {1}" -f (Get-Date), $t) }

function Get-Checked($from, [string]$to) {
    Invoke-WebRequest -Uri $from.url -OutFile $to -UseBasicParsing
    $sha = (Get-FileHash -LiteralPath $to -Algorithm SHA256).Hash
    if ($sha -ne $from.sha) { Remove-Item -LiteralPath $to -Force; throw "The download isn't the file it should be ($sha), so I threw it away." }
}

function Stop-Reader {
    if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $task
        Unregister-ScheduledTask -TaskName $task -Confirm:$false
        Start-Sleep -Seconds 2
    }
}

try {
    Set-Content -LiteralPath $log -Value "$(Get-Date -Format 'yyyy-MM-dd') $(if ($Remove) { 'removing' } else { 'installing' })"
    $me = New-Object Security.Principal.WindowsPrincipal ([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Windows did not give permission.' }
    Stop-Reader
    if (Test-Path -LiteralPath $dir) { Remove-Item -LiteralPath $dir -Recurse -Force }
    if ($Remove) {
        Say 'Removed. The small driver PawnIO stays, because other programs may use it. You can uninstall it in Windows Settings, under Apps.'
        return
    }

    $null = New-Item -ItemType Directory -Path $dir
    Say 'Downloading LibreHardwareMonitor...'
    $zip = Join-Path $dir 'download.zip'
    Get-Checked $monitor $zip
    Expand-Archive -LiteralPath $zip -DestinationPath $dir -Force
    Remove-Item -LiteralPath $zip -Force
    $lib = Get-ChildItem -LiteralPath $dir -Recurse -Filter 'LibreHardwareMonitorLib.dll' | Select-Object -First 1
    if (-not $lib) { throw 'LibreHardwareMonitorLib.dll is not in the download.' }

    $have = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PawnIO' -ErrorAction SilentlyContinue
    if ($have -and [version]($have.DisplayVersion) -ge [version]'2.0') { Say "The sensor driver PawnIO $($have.DisplayVersion) is already here." }
    else {
        Say 'Installing the sensor driver PawnIO...'
        $exe = Join-Path $dir 'PawnIO_setup.exe'
        Get-Checked $driver $exe
        $p = Start-Process -FilePath $exe -ArgumentList '-install', '-silent' -Wait -PassThru
        if ($p.ExitCode -notin 0, 3010) { throw "The driver's installer stopped with code $($p.ExitCode)." }
        if ($p.ExitCode -eq 3010) { Say 'Windows wants a restart before the driver works.' }
        Remove-Item -LiteralPath $exe -Force
    }

    $home2 = $lib.DirectoryName
    $reader = Join-Path $home2 'read cpu temperature.ps1'
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'read cpu temperature.ps1') -Destination $reader -Force
    Get-ChildItem -LiteralPath $home2 -Recurse -File | Unblock-File
    if ($home2 -ne $dir) { Set-Content -LiteralPath (Join-Path $dir 'where.txt') -Value $home2 -Encoding UTF8 }
    $run = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$reader`""
    $rules = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    $who = New-ScheduledTaskPrincipal -UserId 'NT AUTHORITY\SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    $null = Register-ScheduledTask -TaskName $task -Action $run -Trigger (New-ScheduledTaskTrigger -AtStartup) -Settings $rules -Principal $who -Description 'Reads the CPU temperature for Bebop. Reads only, uses no network.'
    Start-ScheduledTask -TaskName $task
    Say 'Waiting for the first temperature...'
    $file = Join-Path $home2 'cpu.txt'
    $line = @()
    foreach ($i in 1..40) {
        Start-Sleep -Milliseconds 750
        if (Test-Path -LiteralPath $file) { $line = "$(Get-Content -LiteralPath $file -Raw)" -split "`t"; if ($line.Count -ge 3) { break } }
    }
    if ($line.Count -lt 3) { throw 'It is installed, but no temperature came within 30 seconds.' }
    if ($line[1] -eq 'error') { throw "It is installed, but it can't read the temperature: $($line[2])" }
    Say "Done. Your CPU is at $($line[1]) C ($($line[2]))."
} catch {
    Say "That didn't work: $($_.Exception.Message)"
}
