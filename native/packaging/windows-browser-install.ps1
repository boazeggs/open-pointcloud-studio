$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms, System.Drawing
$proof=New-Item -ItemType Directory -Path proof
function Screenshot([string]$name) {
    $size=[Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp=New-Object Drawing.Bitmap $size.Width,$size.Height
    $gfx=[Drawing.Graphics]::FromImage($bmp)
    try {
        $gfx.CopyFromScreen($size.Location,[Drawing.Point]::Empty,$size.Size)
        $bmp.Save((Join-Path $proof "$name.png"),[Drawing.Imaging.ImageFormat]::Png)
    } finally { $gfx.Dispose(); $bmp.Dispose() }
}
# A newly provisioned Windows desktop can have its privacy setup in front.
# Ask the installer window itself to render each page into the bitmap.
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class WizardWindow {
    [StructLayout(LayoutKind.Sequential)]
    public struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out Rect r);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
}
'@
function SaveWizard($window,[string]$name) {
    $h=[IntPtr]$window.Current.NativeWindowHandle
    $rect=New-Object WizardWindow+Rect
    if (![WizardWindow]::GetWindowRect($h,[ref]$rect)) { throw 'Cannot read wizard bounds' }
    $bmp=New-Object Drawing.Bitmap ($rect.Right-$rect.Left),($rect.Bottom-$rect.Top)
    $gfx=[Drawing.Graphics]::FromImage($bmp)
    $dc=$gfx.GetHdc()
    try {
        if (![WizardWindow]::PrintWindow($h,$dc,2)) { throw 'Cannot render wizard' }
    } finally { $gfx.ReleaseHdc($dc); $gfx.Dispose() }
    try { $bmp.Save((Join-Path $proof "$name.png"),[Drawing.Imaging.ImageFormat]::Png) }
    finally { $bmp.Dispose() }
}
function Windows {
    [Windows.Automation.AutomationElement]::RootElement.FindAll([Windows.Automation.TreeScope]::Children,[Windows.Automation.Condition]::TrueCondition)
}
function Press($item) {
    $name=$item.Current.Name
    $action=$null
    if ($item.TryGetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern,[ref]$action)) { $action.Select() }
    elseif ($item.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern,[ref]$action)) { $action.Invoke() }
    else { throw "No press action for $name" }
    Write-Host "Selected $name"
}
$os=Get-CimInstance Win32_OperatingSystem
Write-Host "$($os.Caption) $($os.Version) $($os.BuildNumber); architecture $env:PROCESSOR_ARCHITECTURE"
$asset='open-pointcloud-studio_2026.48.0_x64-setup.exe'
$dst=Join-Path "$env:USERPROFILE\Downloads" $asset
$target=Join-Path $env:LOCALAPPDATA 'Programs\Open Pointcloud Studio\open-pointcloud-studio.exe'
if ((Test-Path $dst) -or (Test-Path $target)) { throw 'Expected a fresh installation' }
$edge=@("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe","$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (!$edge) { throw 'Edge missing' }
Write-Host "Edge $((Get-Item $edge).VersionInfo.ProductVersion)"
$url="https://github.com/OpenAEC-Foundation/open-pointcloud-studio/releases/download/v2026.48.0/$asset"
Start-Process $edge -ArgumentList @('--no-first-run',"$url")
$end=(Get-Date).AddSeconds(95)
while (!(Test-Path -LiteralPath $dst) -and (Get-Date) -lt $end) { Start-Sleep 1 }
if (!(Test-Path $dst)) {
    Start-Process $edge -ArgumentList 'edge://downloads'
    Start-Sleep 3
    Screenshot 'download-status'
    throw 'Edge did not complete the download'
}
# Edge may publish the final name just before it finishes the origin stream.
$end=(Get-Date).AddSeconds(30)
do {
    $zone=@(Get-Content -LiteralPath $dst -Stream Zone.Identifier -ErrorAction SilentlyContinue)
    if ('ZoneId=3' -in $zone) { break }
    Start-Sleep -Milliseconds 400
} until ((Get-Date) -ge $end)
if ('ZoneId=3' -notin $zone) { throw 'Missing internet zone on download' }
# The origin URL can contain temporary redirect parameters. Record the zone only.
Write-Host 'Edge downloaded the installer with ZoneId=3'
$sha=(Get-FileHash $dst).Hash
if ($sha -ne '6e7aa372e05f951fdbf0d3aa595f0beda400afbe323dde4c7b7c77e9eb35014c') { throw "Unexpected digest $sha" }
$sig=Get-AuthenticodeSignature $dst
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Impertio Studio B\.V\.' -or !$sig.TimeStamperCertificate) { throw "Unexpected signature $($sig.Status)" }
Write-Host "SHA256 $sha; Authenticode $($sig.Status); $($sig.SignerCertificate.Subject); timestamp $($sig.TimeStamperCertificate.Subject)"
# Request a current-user installation and English wizard, retaining its ordinary pages.
$start=New-Object Diagnostics.ProcessStartInfo $dst,'/CURRENTUSER /LANG=english'
$start.UseShellExecute=$true
$opened=[Diagnostics.Process]::Start($start)
$until=(Get-Date).AddMinutes(2)
$n=0
$finished=$false
$seen=@{}
while ((Get-Date) -lt $until -and !$finished) {
    Start-Sleep -Milliseconds 700
    foreach ($win in (Windows)) {
        $title=$win.Current.Name
        if ($title -notmatch 'Setup.*Open Pointcloud Studio|Open File - Security Warning') { continue }
        $controls=$win.FindAll([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.Condition]::TrueCondition)
        $labels=@($controls | ForEach-Object { $_.Current.Name })
        if ($title -like '*Security Warning*') {
            if (($labels -join ' ') -notmatch 'open-pointcloud-studio_2026.48.0_x64-setup.exe') { continue }
            $run=$controls | Where-Object {$_.Current.Name -eq 'Run'} | Select-Object -First 1
            if ($run) { Screenshot 'shell-warning'; Press $run }
            continue
        }
        $buttons=@($controls | Where-Object {$_.Current.ControlType.ProgrammaticName -eq 'ControlType.Button' -and !$_.Current.IsOffscreen})
        $radio=$controls | Where-Object {$_.Current.Name -like 'I accept the agreement*' -and !$_.Current.IsOffscreen} | Select-Object -First 1
        if ($radio) {
            $selection=$radio.GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern)
            if (!$selection.Current.IsSelected) { Press $radio; Start-Sleep -Milliseconds 300 }
        }
        $next=$buttons | Where-Object {$_.Current.Name -match '^(Next( >)?|Install|Finish)$' -and $_.Current.IsEnabled} | Select-Object -First 1
        if (!$next) { continue }
        $key=($labels | Where-Object { $_ -match 'License Agreement|Select Destination|Additional Tasks|Ready to Install|Completing|Welcome' } | Select-Object -First 1)
        if (!$key) { $key=$next.Current.Name }
        if (!$seen.ContainsKey($key)) {
            $seen[$key]=$true; $n++; SaveWizard $win "wizard-$n"; Write-Host "Wizard page $key"
        }
        $finish=$next.Current.Name -eq 'Finish'
        Press $next
        if ($finish) { $finished=$true }
    }
}
if (!$finished) {
    Screenshot 'installation-status'
    Write-Host 'Top-level window titles:'
    (Windows) | ForEach-Object { Write-Host $_.Current.Name }
    throw 'Wizard did not reach Finish'
}
$different=@(Get-ChildItem "$proof/wizard-*.png" | Get-FileHash | Select-Object -ExpandProperty Hash -Unique)
if ($different.Count -lt 4) { throw 'Expected distinct images of the installation pages' }
if (!(Test-Path $target)) { throw 'Installed executable missing' }
$installed=Get-AuthenticodeSignature $target
if ($installed.Status -ne 'Valid' -or $installed.SignerCertificate.Thumbprint -ne $sig.SignerCertificate.Thumbprint) { throw 'Unexpected installed signature' }
Write-Host "Installed executable signed by $($installed.SignerCertificate.Subject)"
