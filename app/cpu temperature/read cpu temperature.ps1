# Reads the processor's temperature with LibreHardwareMonitor's library and keeps the newest one in "cpu.txt" next to it.
# Runs in the background as the Windows task "Bebop CPU temperature". It only reads the processor's sensors.
# It opens no window and no network port. The line is: time <tab> degrees <tab> name of the sensor, or: time <tab> error <tab> what.
param([string]$Folder = $PSScriptRoot, [int]$Times = 0)
$ErrorActionPreference = 'Stop'
$inv = [Globalization.CultureInfo]::InvariantCulture
$out = Join-Path $Folder 'cpu.txt'

function Save([string]$what, [string]$name) {
    $line = "{0}`t{1}`t{2}" -f [DateTimeOffset]::UtcNow.ToUnixTimeSeconds(), $what, ($name -replace '\s+', ' ')
    try {
        [IO.File]::WriteAllText("$out.new", $line)
        Move-Item -LiteralPath "$out.new" -Destination $out -Force
    } catch {}    # Bebop was just reading it: the next one is 2 seconds away
}

try {
    # the library asks for exact versions of the files next to it, so this hands it whichever one is there
    Add-Type -TypeDefinition @'
using System; using System.IO; using System.Reflection;
public static class BebopLoader {
    static string folder;
    public static void Use(string f) { folder = f; AppDomain.CurrentDomain.AssemblyResolve += Find; }
    static Assembly Find(object sender, ResolveEventArgs e) {
        string p = Path.Combine(folder, new AssemblyName(e.Name).Name + ".dll");
        return File.Exists(p) ? Assembly.LoadFrom(p) : null;
    }
}
'@
    [BebopLoader]::Use($Folder)
    $null = [Reflection.Assembly]::LoadFrom((Join-Path $Folder 'LibreHardwareMonitorLib.dll'))
    $pc = New-Object LibreHardwareMonitor.Hardware.Computer
    $pc.IsCpuEnabled = $true
    $pc.Open()
} catch {
    Save 'error' "$($_.Exception.Message)"
    exit 1
}

$best = 'Core (Tctl/Tdie)', 'CPU Package', 'Core (Tctl)', 'Core (Tdie)', 'Core Average'
$n = 0
while ($true) {
    try {
        $found = @{}
        foreach ($h in $pc.Hardware) {
            $h.Update()
            foreach ($s in $h.Sensors) {
                if ("$($s.SensorType)" -eq 'Temperature' -and $null -ne $s.Value -and $s.Value -gt 0) { $found[$s.Name] = [double]$s.Value }
            }
        }
        $name = $best | Where-Object { $found.ContainsKey($_) } | Select-Object -First 1
        if ($name) { Save $found[$name].ToString('0.0', $inv) $name }
        else { Save 'error' "no processor temperature, found: $($found.Keys -join ', ')" }
    } catch {
        Save 'error' "$($_.Exception.Message)"
    }
    $n++
    if ($Times -and $n -ge $Times) { break }
    Start-Sleep -Seconds 2
}
$pc.Close()
