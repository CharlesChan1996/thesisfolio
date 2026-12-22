<#
.SYNOPSIS
  Build, sign (optional) and publish a thesisfolio GitHub release.
.EXAMPLE
  $env:QS_CERT_PFX = 'D:\keys\thesisfolio-CodeSign.pfx'; $env:QS_CERT_PASSWORD = '***'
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
  # copy repo sources into dist-src (same layout as installed app)
  foreach ($d in 'thesisfolio','strategies','configs','reference','scripts','config','certs','research_desk') {
    Copy-Item (Join-Path $root $d) (Join-Path $DistSrc $d) -Recurse -Force
  }
  New-Item -ItemType Directory -Force -Path (Join-Path $DistSrc '.vntrader') | Out-Null
  Copy-Item (Join-Path $root '*.cmd') (Join-Path $DistSrc '') -Force
  Copy-Item (Join-Path $root 'AGENTS.md') (Join-Path $DistSrc 'AGENTS.md') -Force
  Copy-Item (Join-Path $root 'vnpy_duckdb') (Join-Path $DistSrc 'python\Lib\site-packages\vnpy_duckdb') -Recurse -Force
  Copy-Item (Join-Path $root 'pi\thesisfolio') (Join-Path $DistSrc 'pi-agent\packages\thesisfolio') -Recurse -Force
  Copy-Item (Join-Path $root 'config\vt_setting.template.json') (Join-Path $DistSrc '.vntrader\vt_setting.json') -Force
  & $Iscc (Join-Path $root 'installer\thesisfolio.iss')
  if ($LASTEXITCODE -ne 0) { throw "ISCC failed ($LASTEXITCODE)" }
}

$exe = Join-Path $root "installer\output\thesisfolio-Setup-$Version-x64.exe"
if (-not (Test-Path $exe)) { throw "installer not found: $exe" }

if (-not $SkipSign -and $env:QS_CERT_PFX) {
  $signtool = 'C:\Program Files (x86)\Windows Kits\10\bin\10.0.22621.0\x64\signtool.exe'
  & $signtool sign /fd sha256 /td sha256 /tr http://timestamp.digicert.com /f $env:QS_CERT_PFX /p $env:QS_CERT_PASSWORD $exe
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
$args = @('release','create',$tag,(Join-Path $assets "thesisfolio-Setup-$Version-x64.exe"),(Join-Path $assets 'SHA256SUMS.txt'),
          '--title',"thesisfolio $tag",'--notes-file',(Join-Path $root 'CHANGELOG.md'))
if ($Draft) { $args += '--draft' }
gh @args
Write-Host "Released $tag"
