<#
.SYNOPSIS
  Builds the signed release bundle (.aab) for Google Play on this computer.

.DESCRIPTION
  The first run creates the Play upload key: a keystore in -KeyDir (default
  %USERPROFILE%\.choir-scan-keys) with a random password, and keystore.properties in the
  repo root (git-ignored) that the release build reads. A copy of keystore.properties is
  kept beside the keystore, so a fresh clone can be set up by copying it back.

  Back up the -KeyDir folder (password manager or private cloud folder). With Play App
  Signing, Google holds the real app signing key, so a lost upload key can be reset
  through Play Console support, but that takes days.

  versionCode defaults to the date and hour (yyMMddHH), so each bundle is higher than
  the last. Play refuses a versionCode it has seen before.

.EXAMPLE
  .\tools\release-bundle.ps1
  Pulls, builds app\build\outputs\bundle\release\app-release.aab and opens its folder.

.EXAMPLE
  .\tools\release-bundle.ps1 -VersionName 0.2.0 -NoPull
#>
param(
    [string]$KeyDir = (Join-Path $env:USERPROFILE '.choir-scan-keys'),
    [int]$VersionCode = [int](Get-Date -Format 'yyMMddHH'),
    [string]$VersionName,   # overrides versionName in app/build.gradle.kts
    [switch]$NoPull
)
$ErrorActionPreference = 'Continue'
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
$env:ANDROID_HOME = $sdk

# The Kotlin Gradle plugin can't read newer Java versions (25 fails with just "25.0.3"),
# so pick a JDK 17 to 24: JAVA_HOME if it is one, else Android Studio's or an IDE-downloaded one.
function Get-JdkMajor([string]$home_) {
    $java = Join-Path $home_ 'bin\java.exe'
    if (-not (Test-Path $java)) { return 0 }
    $line = cmd /c "`"$java`" -version 2>&1" | Select-Object -First 1
    if ($line -match 'version "(\d+)') { return [int]$Matches[1] } else { return 0 }
}
$candidates = @($env:JAVA_HOME) +
    @(Get-ChildItem 'C:\Program Files\Android' -Directory -ErrorAction SilentlyContinue | ForEach-Object { Join-Path $_.FullName 'jbr' }) +
    @(Get-ChildItem "$env:USERPROFILE\.jdks", 'C:\Program Files\Java', 'C:\Program Files\Eclipse Adoptium', 'C:\Program Files\Microsoft' -Directory -ErrorAction SilentlyContinue | ForEach-Object FullName)
$jdk = $candidates | Where-Object { $_ } | Where-Object { $m = Get-JdkMajor $_; $m -ge 17 -and $m -le 24 } | Select-Object -First 1
if (-not $jdk) { throw 'No JDK 17 to 24 found. Install one (e.g. Temurin 21) or set JAVA_HOME to it.' }
$env:JAVA_HOME = $jdk
Write-Host "JAVA_HOME = $env:JAVA_HOME"

# --- Upload key ----------------------------------------------------------
$props = Join-Path $repo 'keystore.properties'
$keystore = Join-Path $KeyDir 'choir-scan-upload.jks'
$savedProps = Join-Path $KeyDir 'keystore.properties'
if (-not (Test-Path $props) -and (Test-Path $savedProps)) {
    Copy-Item $savedProps $props
    Write-Host "Restored keystore.properties from $KeyDir"
}
if (-not (Test-Path $props)) {
    if (Test-Path $keystore) { throw "$keystore exists but keystore.properties is missing. Restore it from your backup." }
    New-Item -ItemType Directory -Force $KeyDir | Out-Null
    $chars = [char[]]'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $pass = -join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] })
    $keytool = Join-Path $env:JAVA_HOME 'bin\keytool.exe'
    & $keytool -genkeypair -v -keystore $keystore -storetype PKCS12 -alias upload `
        -keyalg RSA -keysize 4096 -validity 10000 `
        -storepass $pass -keypass $pass -dname 'CN=Choir Scan upload key'
    if ($LASTEXITCODE -ne 0) { throw 'keytool failed' }
    $storePath = $keystore -replace '\\', '/'
    @"
storeFile=$storePath
storePassword=$pass
keyAlias=upload
keyPassword=$pass
"@ | Set-Content -Encoding ASCII $props
    Copy-Item $props $savedProps
    Write-Host ''
    Write-Host "Created the upload key: $keystore" -ForegroundColor Green
    Write-Host "Back up the folder $KeyDir now (it holds the key and its password)." -ForegroundColor Yellow
    Write-Host ''
}

# --- Source --------------------------------------------------------------
if (-not $NoPull) {
    git pull --ff-only
    if ($LASTEXITCODE -ne 0) { throw 'git pull failed (local changes or a diverged branch). Use -NoPull to build as is.' }
}

# --- Build ---------------------------------------------------------------
$gradleArgs = @(':app:bundleRelease', "-PversionCode=$VersionCode")
if ($VersionName) { $gradleArgs += "-PversionName=$VersionName" }
Write-Host "Building release bundle, versionCode $VersionCode"
& .\gradlew.bat @gradleArgs
if ($LASTEXITCODE -ne 0) { throw 'Gradle build failed' }

$aab = Join-Path $repo 'app\build\outputs\bundle\release\app-release.aab'
if (-not (Test-Path $aab)) { throw "Bundle not found at $aab" }
$jarsigner = Join-Path $env:JAVA_HOME 'bin\jarsigner.exe'
$check = & $jarsigner -verify $aab 2>&1 | Out-String
if ($check -notmatch 'jar verified') { throw "The bundle is not signed: $check" }
$mb = [math]::Round((Get-Item $aab).Length / 1MB, 1)
Write-Host ''
Write-Host "Signed bundle: $aab ($mb MB, versionCode $VersionCode)" -ForegroundColor Green
Write-Host 'Upload it in Play Console: Test and release > (track) > Create new release.'
explorer.exe (Split-Path $aab)
