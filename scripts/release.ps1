<#
.SYNOPSIS
  Build, sign (optional) and publish a thesisfolio GitHub release.
.EXAMPLE
  $env:THESISFOLIO_CERT_PFX = 'D:\keys\thesisfolio-CodeSign.pfx'; $env:THESISFOLIO_CERT_PASSWORD = '***'
  .\scripts\release.ps1
.NOTES
  Requires: Inno Setup 6 (ISCC.exe), git, GitHub CLI (gh auth login).
  The installer is built from a prepared dist-src/ folder (see installer/README.md).
#>
param(
  [string]$Version = (Get-Content (Join-Path $PSScriptRoot '..\VERSION') -Raw).Trim(),
  [string]$DistSrc = (Join-Path $PSScriptRoot '..\dist-src'),
  [string]$Iscc = 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe',
  [switch]$SkipBuild,
  [switch]$SkipSign,
  [switch]$Draft
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$repo = (Resolve-Path $root).Path

if (-not (Test-Path (Join-Path $root 'VERSION')) -or ((Get-Content (Join-Path $root 'VERSION') -Raw).Trim() -ne $Version)) {
  throw "VERSION file must equal $Version"
}

if (-not $SkipBuild) {
  if (-not (Test-Path $DistSrc)) { throw "dist-src not found: $DistSrc (see installer/README.md)" }
  # clean stale repo sources / old package names before copying (keep python, runtime, pi-agent runtime)
  foreach ($d in 'thesisfolio','quantstudio','strategies','configs','reference','scripts','config','certs','research_desk','data','workbench') {
    $target = Join-Path $DistSrc $d
    if (Test-Path $target) { Remove-Item $target -Recurse -Force }
  }
  Get-ChildItem -Path $DistSrc -Filter '*.cmd' -File -ErrorAction SilentlyContinue | Remove-Item -Force
  if (Test-Path (Join-Path $DistSrc 'pi-agent\packages\quantstudio')) {
    Remove-Item (Join-Path $DistSrc 'pi-agent\packages\quantstudio') -Recurse -Force
  }
  if (Test-Path (Join-Path $DistSrc 'pi-agent\packages\thesisfolio')) {
    Remove-Item (Join-Path $DistSrc 'pi-agent\packages\thesisfolio') -Recurse -Force
  }
  foreach ($f in @('pi-agent\auth.json','pi-agent\sessions')) {
    $target = Join-Path $DistSrc $f
    if (Test-Path $target) { Remove-Item $target -Recurse -Force }
  }
  # copy repo sources into dist-src (same layout as installed app)
  foreach ($d in 'thesisfolio','strategies','configs','reference','scripts','config','certs','research_desk','workbench') {
    Copy-Item (Join-Path $root $d) (Join-Path $DistSrc $d) -Recurse -Force
  }
  New-Item -ItemType Directory -Force -Path (Join-Path $DistSrc '.vntrader') | Out-Null
  New-Item -ItemType Directory -Force -Path (Join-Path $DistSrc 'data') | Out-Null
  Copy-Item (Join-Path $root '*.cmd') (Join-Path $DistSrc '') -Force
  foreach ($f in @('AGENTS.md','README.md','README.en.md','VERSION','CHANGELOG.md','THIRD_PARTY_NOTICES.md')) {
    if (Test-Path (Join-Path $root $f)) { Copy-Item (Join-Path $root $f) (Join-Path $DistSrc $f) -Force }
  }
  Copy-Item (Join-Path $root 'vnpy_duckdb') (Join-Path $DistSrc 'python\Lib\site-packages\vnpy_duckdb') -Recurse -Force
  Copy-Item (Join-Path $root 'pi\thesisfolio') (Join-Path $DistSrc 'pi-agent\packages\thesisfolio') -Recurse -Force
  Copy-Item (Join-Path $root 'pi\settings.template.json') (Join-Path $DistSrc 'pi-agent\settings.json') -Force
  Copy-Item (Join-Path $root 'pi\mcp.template.json') (Join-Path $DistSrc 'pi-agent\mcp.json') -Force
  Copy-Item (Join-Path $root 'config\vt_setting.template.json') (Join-Path $DistSrc '.vntrader\vt_setting.json') -Force
  # v0.4.9: 随包齐全性核对（前端/运行时/Pi/技能/声明），缺件不打包
  & (Join-Path $DistSrc 'python\python.exe') -X utf8 (Join-Path $root 'scripts\check_bundle.py') --root $DistSrc --mode installer
  if ($LASTEXITCODE -ne 0) { throw "check_bundle failed ($LASTEXITCODE)" }
  & $Iscc "/DDistSrc=$DistSrc" (Join-Path $root 'installer\thesisfolio.iss')
  if ($LASTEXITCODE -ne 0) { throw "ISCC failed ($LASTEXITCODE)" }
}

$exe = Join-Path $root "installer\output\thesisfolio-Setup-$Version-x64.exe"
if (-not (Test-Path $exe)) { throw "installer not found: $exe" }

$certPfx = $env:THESISFOLIO_CERT_PFX
if (-not $certPfx) { $certPfx = $env:QS_CERT_PFX }  # legacy alias
$certPassword = $env:THESISFOLIO_CERT_PASSWORD
if (-not $certPassword) { $certPassword = $env:QS_CERT_PASSWORD }
$defaultPfx = 'D:\keys\thesisfolio-CodeSign.pfx'
if (-not $certPfx -and (Test-Path $defaultPfx)) { $certPfx = $defaultPfx }
$pwdFile = $env:THESISFOLIO_CERT_PASSWORD_FILE
if (-not $pwdFile) { $pwdFile = 'D:\keys\thesisfolio-CodeSign.pwd' }
if (-not $certPassword -and (Test-Path $pwdFile)) {
  $sec = (Get-Content $pwdFile -Raw).Trim() | ConvertTo-SecureString
  $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
  try { $certPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
  finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}
if (-not $SkipSign -and $certPfx) {
  if (-not $certPassword) { throw "Certificate password not set (set THESISFOLIO_CERT_PASSWORD or THESISFOLIO_CERT_PASSWORD_FILE)" }
  $signtool = 'C:\Program Files (x86)\Windows Kits\10\bin\10.0.22621.0\x64\signtool.exe'
  & $signtool sign /fd sha256 /td sha256 /tr http://timestamp.digicert.com /f $certPfx /p $certPassword $exe
  if ($LASTEXITCODE -ne 0) { throw "signtool sign failed" }
}

$hash = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower()
$assets = Join-Path $root 'release-assets'
New-Item -ItemType Directory -Force -Path $assets | Out-Null
Copy-Item $exe $assets -Force
"$hash  $(Split-Path $exe -Leaf)" | Set-Content (Join-Path $assets 'SHA256SUMS.txt') -Encoding ascii

$tag = "v$Version"
git tag -f $tag
git push -f origin $tag
$releaseTitle = "thesisfolio $tag"
$notesFile = Join-Path $root 'CHANGELOG.md'
gh release view $tag *> $null
if ($LASTEXITCODE -eq 0) {
  gh release upload $tag (Join-Path $assets "thesisfolio-Setup-$Version-x64.exe") (Join-Path $assets 'SHA256SUMS.txt') --clobber
  if ($LASTEXITCODE -ne 0) { throw "gh release upload failed" }
  gh release edit $tag --title $releaseTitle --notes-file $notesFile
  if ($LASTEXITCODE -ne 0) { throw "gh release edit failed" }
} else {
  $args = @('release','create',$tag,(Join-Path $assets "thesisfolio-Setup-$Version-x64.exe"),(Join-Path $assets 'SHA256SUMS.txt'),
            '--title',$releaseTitle,'--notes-file',$notesFile)
  if ($Draft) { $args += '--draft' }
  gh @args
  if ($LASTEXITCODE -ne 0) { throw "gh release create failed" }
}
Write-Host "Released $tag"
