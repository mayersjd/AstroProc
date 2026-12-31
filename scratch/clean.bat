@echo off
rem Removes the temporary folders that AstroProc's tests left behind (issue #1601).
rem Double-click it. It lists what it found and asks before it removes anything.
rem
rem It looks only in your Windows temporary folder, and only takes folders whose
rem name is one that AstroProc's tests give, plus eight random characters.
rem Photos, results, settings and AstroProc itself are somewhere else.
setlocal
set "SELF=%~f0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$t = [IO.File]::ReadAllText($env:SELF); & ([scriptblock]::Create($t.Substring($t.LastIndexOf('#POWERSHELL#') + 12)))"
echo.
if not "%~1"=="/nopause" pause
exit /b
#POWERSHELL#

$ErrorActionPreference = 'Stop'

# The names the tests have used from 1.0.0 to 2.0.0. Names that another program could use too are left out on purpose.
$names = @(
    'astrogui_home_', 'astrogui_pics_', 'astrogui_list_', 'astroproc_home_', 'astroproc_selftest_', 'astroproc-bench-',
    'astroplan-live-', 'astrocore_gx_', 'astrocore_sn_', 'astrocore_hot_',
    'dsp_gear_', 'dsp_focal_', 'dsp_presets_', 'eclipseproc_test_readers_', 'eclipseproc_limb_',
    'planetproc_noise_', 'planetproc_pool_', 'planetproc_combine_gear_', 'planetproc_combine_', 'planetproc_check_',
    'planetproc_scales_', 'planetproc_derotate_', 'planetproc_stacknoise_', 'planetproc_soft_', 'planetproc_cut_',
    'planetproc_colours_', 'solarproc_check_', 'solarproc_halpha_', 'lunarproc_check_',
    'resultscheck_', 'rename_home_', 'rename_check_', 'logcheck_', 'librarycheck_', 'historycheck_', 'help_check_',
    'doctorcheck_', 'releasecheck_', 'tourcheck_', 'uxaudit_', 'gallerycheck_', 'comparecheck_', 'diagnosis_check_',
    'updatedialog_', 'relupdate_', 'overview_win_', 'audit-measure-', 'realsample_', 'linearcheck_', 'guidecheck_',
    'endingcheck_', 'adjustcheck_'
)
$pattern = '^(' + (($names | ForEach-Object { [regex]::Escape($_) }) -join '|') + ')[a-z0-9_]{8}$'
$hours = 6                                             # newer ones may belong to a test that still runs
$link = [IO.FileAttributes]::ReparsePoint

function Get-Size([string] $folder) {
    # The size of all files in a folder, without a look at what links in it lead to
    $sum = 0L
    $todo = New-Object 'System.Collections.Generic.Stack[string]'
    $todo.Push($folder)
    while ($todo.Count) {
        try {
            foreach ($x in (New-Object IO.DirectoryInfo $todo.Pop()).GetFileSystemInfos()) {
                if ($x.Attributes -band $link) { continue }
                if ($x -is [IO.DirectoryInfo]) { $todo.Push($x.FullName) } else { $sum += $x.Length }
            }
        } catch { }                                    # a folder that can't be read counts as empty
    }
    $sum
}

function Format-Size([long] $n) {
    if ($n -ge 1GB) { '{0:N1} GB' -f ($n / 1GB) } else { '{0:N0} MB' -f [math]::Ceiling($n / 1MB) }
}

$temp = (Get-Item -LiteralPath ([IO.Path]::GetTempPath())).FullName.TrimEnd('\')
Write-Host "Looking in $temp"
$now = Get-Date
$ours = @((New-Object IO.DirectoryInfo $temp).GetDirectories() | Where-Object {
        $_.Name -cmatch $pattern -and -not ($_.Attributes -band $link) })
$found = @($ours | Where-Object { ($now - $_.LastWriteTime).TotalHours -ge $hours -and ($now - $_.CreationTime).TotalHours -ge $hours })
$recent = $ours.Count - $found.Count
if ($recent) { Write-Host "$recent folder(s) from the last $hours hours are left alone: a test may still use them." }
if (-not $found.Count) { Write-Host 'Nothing to remove.'; return }

Write-Host "Measuring $($found.Count) folders..."
$rows = $found | ForEach-Object {
    [pscustomobject]@{ Name = $_.Name.Substring(0, $_.Name.Length - 8) + '*'; Size = (Get-Size $_.FullName) }
} | Group-Object Name | ForEach-Object {
    [pscustomobject]@{ Folders = $_.Count; Bytes = [long]($_.Group | Measure-Object Size -Sum).Sum; Name = $_.Name }
} | Sort-Object Bytes -Descending
$rows | ForEach-Object { Write-Host ('{0,6} x {1,-30} {2,10}' -f $_.Folders, $_.Name, (Format-Size $_.Bytes)) }
$total = [long]($rows | Measure-Object Bytes -Sum).Sum
Write-Host "Together: $($found.Count) folders, $(Format-Size $total)."
Write-Host ''
Write-Host 'They are deleted for good, not moved to the Recycle Bin.'
$answer = Read-Host 'Type YES to remove them, or just press Enter to leave them'
if ($answer -cne 'YES') { Write-Host 'Nothing was removed.'; return }

$left = @()
$i = 0
foreach ($f in $found) {
    $i++
    Write-Progress -Activity 'Removing' -Status $f.Name -PercentComplete (100 * $i / $found.Count)
    # rd takes away links without following them, and read-only files; \\?\ is for paths over 260 characters
    # (what it can't remove, because a program has it open, is listed below)
    & $env:ComSpec /d /c "rd /s /q `"\\?\$($f.FullName)`" >nul 2>nul"
    if (Test-Path -LiteralPath $f.FullName) { $left += $f }
}
Write-Progress -Activity 'Removing' -Completed
Write-Host "Removed $($found.Count - $left.Count) of $($found.Count) folders."
if ($left.Count) {
    Write-Host 'These could not be removed whole. Something still uses them: restart the computer and run this again.'
    $left | ForEach-Object { Write-Host "  $($_.FullName)" }
}
