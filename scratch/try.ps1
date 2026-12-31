$ErrorActionPreference = 'Stop'
$root = 'D:\Jane Doe & Co\Temp'; $out = 'D:\outside'
New-Item -ItemType Directory -Force $root, $out | Out-Null
Set-Content "$out\mine.txt" 'mine'
$env:TEMP = $root; $env:TMP = $root
$go = @('astrogui_home_ab12_xyz', 'astrogui_home_zzzzzzz1', 'dsp_gear__x9y8z7w', 'relupdate_abcdefgh', 'astroplan-live-0abc_def')
$stay = @('astrogui_home_short', 'astrogui_home_ABCDEFGH', 'astrogui_home_toolongname', 'lib_abcdefgh', 'my astrogui_home_ab12_xyz', 'Photos', 'astrogui_pics_newnewnw')
foreach ($n in $go + $stay) { New-Item -ItemType Directory "$root\$n\sub" | Out-Null; Set-Content "$root\$n\sub\a.txt" ('x' * 3000000) }
Set-Content "$root\dsp_focal_abcdefgh" 'a file, not a folder'
cmd /c mklink /J "$root\dsp_focal_linklink" $out | Out-Null                       # a link with one of our names
cmd /c mklink /J "$root\relupdate_abcdefgh\Results" $out | Out-Null               # a link inside one of ours
(Get-Item "$root\dsp_gear__x9y8z7w\sub\a.txt").IsReadOnly = $true
(Get-Item "$root\astroplan-live-0abc_def\sub\a.txt").Attributes = 'Hidden,ReadOnly,System'
$deep = "\\?\$root\astrogui_home_ab12_xyz" + ('\' + 'd' * 60) * 5
[IO.Directory]::CreateDirectory($deep) | Out-Null; [IO.File]::WriteAllText("$deep\deep.txt", 'deep')
$old = (Get-Date).AddDays(-2)
Get-ChildItem -Directory $root | Where-Object { $_.Name -ne 'astrogui_pics_newnewnw' -and $_.Name -ne 'dsp_focal_linklink' } | ForEach-Object { $_.CreationTime = $old; $_.LastWriteTime = $old }
function Has($n) { Test-Path -LiteralPath "$root\$n" }
$bad = 0
function Check($ok, $what) { if ($ok) { "ok   $what" } else { "FAIL $what"; $script:bad++ } }
"=== just Enter"; cmd /c "echo.| scratch\clean.bat /nopause"
Check (-not ($go | Where-Object { -not (Has $_) })) 'nothing goes without YES'
"=== small yes"; cmd /c "echo yes| scratch\clean.bat /nopause" | Select-Object -Last 2
Check (-not ($go | Where-Object { -not (Has $_) })) 'nor with a small yes'
"=== YES, one file in use"
$busy = [IO.File]::Open("$root\astrogui_home_zzzzzzz1\sub\a.txt", 'Open', 'Read', 'None')
cmd /c "echo YES| scratch\clean.bat /nopause"
Check (Has 'astrogui_home_zzzzzzz1') 'the one in use is still there'
Check (-not ($go | Where-Object { $_ -ne 'astrogui_home_zzzzzzz1' -and (Has $_) })) 'the others are gone: read-only, hidden, a long path, a link in it'
Check (-not ($stay | Where-Object { -not (Test-Path -LiteralPath "$root\$_\sub\a.txt") })) 'other names and a new one stay'
Check ((Has 'dsp_focal_abcdefgh') -and (Has 'dsp_focal_linklink')) 'a file and a link with such a name stay'
Check ((Get-Content "$out\mine.txt") -eq 'mine') 'what the links lead to is untouched'
$busy.Close(); (Get-Item "$root\astrogui_home_zzzzzzz1").LastWriteTime = $old
"=== again"; cmd /c "echo YES| scratch\clean.bat /nopause"
Check (-not (Has 'astrogui_home_zzzzzzz1')) 'and then the last one goes'
"=== nothing left"; cmd /c "echo YES| scratch\clean.bat /nopause"
"$bad failed"; exit $bad
