<#
.SYNOPSIS
  Builds the debug APK on this computer and installs it on a phone over adb,
  without GitHub Actions.

.DESCRIPTION
  Uses the committed debug keystore, so the APK installs in place over a build that
  came from CI or Firebase App Distribution (same signature, app data kept).
  Local builds have versionCode 1, lower than CI builds, so it installs with -d
  (downgrade allowed, fine for a debuggable APK).

  Needs Android Studio (for its JDK, the SDK, NDK and CMake) and Python 3.10
  (Chaquopy compiles the app's Python with it; found through the py launcher).

.EXAMPLE
  .\tools\build-install.ps1
  Pulls the current branch, builds, installs on the only connected phone.

.EXAMPLE
  .\tools\build-install.ps1 -Pair 192.168.86.112:37123 -Code 123456
  First pairs a phone over wireless debugging (Developer options > Wireless debugging >
  Pair device with pairing code; keep that dialog open while this runs).

.EXAMPLE
  .\tools\build-install.ps1 -Firebase
  Builds and uploads to Firebase App Distribution (needs `firebase login:add` once as
  the account that owns the ChoirScanner Firebase project); install from App Tester.

.EXAMPLE
  .\tools\build-install.ps1 -NoPull -Device 894Y03RY5 -SkipBuild
  Reinstalls the last APK on one phone.
#>
param(
    [string]$Device,        # adb serial, when more than one phone is connected
    [string]$Pair,          # IP:port from the "Pair device with pairing code" dialog
    [string]$Code,          # the 6-digit pairing code
    [switch]$NoPull,        # build the working tree as it is
    [switch]$SkipBuild,     # install the APK already built
    [switch]$Tests,         # also run the unit tests
    [switch]$Firebase,      # upload to Firebase App Distribution instead of installing over adb
    [string]$Notes,         # release notes for -Firebase (default: last commit subject)
    # Set these once in your PowerShell profile or user environment variables.
    [string]$FirebaseAccount = $env:CHOIRSCAN_FIREBASE_ACCOUNT,   # Google account that owns the Firebase project
    [string]$FirebaseApp = $env:CHOIRSCAN_FIREBASE_APP,           # Firebase app ID, 1:...:android:...
    [string]$Testers = 'me'
)
# Native tools (gradle, adb) write progress to stderr; failures are caught via $LASTEXITCODE.
$ErrorActionPreference = 'Continue'
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

# --- Tools ---------------------------------------------------------------
$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
$env:ANDROID_HOME = $sdk
$adb = Join-Path $sdk 'platform-tools\adb.exe'
if (-not (Test-Path $adb)) { throw "adb not found at $adb. Install Android Studio or set ANDROID_HOME." }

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

# --- Source --------------------------------------------------------------
if (-not $NoPull -and -not $SkipBuild) {
    git pull --ff-only
    if ($LASTEXITCODE -ne 0) { throw 'git pull failed (local changes or a diverged branch). Use -NoPull to build as is.' }
}

# --- Build ---------------------------------------------------------------
$apkDir = Join-Path $repo 'app\build\outputs\apk\debug'
if (-not $SkipBuild) {
    $started = Get-Date
    # CI numbers builds with its run number. Local builds count commits plus 20000 (the public repo restarted
    # history, and builds from the old repo reached 10199). Each newer commit installs as an update, also
    # through App Tester (it refuses downgrades).
    if (-not $env:GITHUB_RUN_NUMBER) { $env:GITHUB_RUN_NUMBER = [string](20000 + [int](git rev-list --count HEAD)) }
    Write-Host "versionCode = $env:GITHUB_RUN_NUMBER"
    $tasks = @('assembleDebug')
    if ($Tests) { $tasks = @('testDebugUnitTest') + $tasks }
    & .\gradlew.bat @tasks
    if ($LASTEXITCODE -ne 0) { throw 'Gradle build failed.' }
}
$apk = Get-ChildItem $apkDir -Filter *.apk -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $apk) { throw "No APK in $apkDir." }
if (-not $SkipBuild -and $apk.LastWriteTime -lt $started) { throw "APK $($apk.Name) was not rebuilt; not installing a stale build." }
Write-Host "APK: $($apk.FullName) ($([math]::Round($apk.Length / 1MB)) MB)"

# --- Firebase App Distribution -----------------------------------------
if ($Firebase) {
    $fb = (Get-Command firebase -ErrorAction SilentlyContinue).Source
    if (-not $fb) { $fb = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\firebase.exe' }
    if (-not (Test-Path $fb)) { throw 'Firebase CLI not found. Install it: winget install Google.FirebaseCLI' }
    if (-not $Notes) { $Notes = "$(git log -1 --pretty=%s) ($(git rev-parse --short HEAD), $(git rev-parse --abbrev-ref HEAD), local build)" }
    # Run from a temp folder: the CLI drops firebase-debug.log in the current folder on errors
    Push-Location $env:TEMP
    if (-not $FirebaseApp -or -not $FirebaseAccount) {
        throw 'Set CHOIRSCAN_FIREBASE_APP and CHOIRSCAN_FIREBASE_ACCOUNT (or pass -FirebaseApp and -FirebaseAccount).'
    }
    & $fb appdistribution:distribute $apk.FullName --app $FirebaseApp --groups $Testers --release-notes $Notes --account $FirebaseAccount
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) { throw "Firebase upload failed. If the sign-in expired: firebase login:add (as $FirebaseAccount)." }
    Write-Host 'Uploaded; install it from the App Tester app.'
    return
}

# --- Phone ---------------------------------------------------------------
if ($Pair) {
    if (-not $Code) { throw '-Pair needs -Code too.' }
    & $adb pair $Pair $Code
    if ($LASTEXITCODE -ne 0) { throw 'Pairing failed. Open the pairing dialog again for a fresh code and port.' }
    Start-Sleep -Seconds 2
}

function Get-Phones { & $adb devices | Select-String '\tdevice$' | ForEach-Object { ($_ -split '\t')[0] } }
$phones = @(Get-Phones)
if (-not $phones) {
    # Wireless phones that were paired before advertise themselves over mDNS
    & $adb mdns services | Select-String '_adb-tls-connect' | ForEach-Object {
        $addr = ($_ -split '\s+')[-1]
        & $adb connect $addr | Out-Host
    }
    $phones = @(Get-Phones)
}
if ($Device) {
    if ($phones -notcontains $Device) { throw "Phone $Device is not connected. Connected: $($phones -join ', ')" }
    $target = $Device
} elseif ($phones.Count -eq 1) {
    $target = $phones[0]
} elseif (-not $phones) {
    throw 'No phone connected. Plug one in over USB, or pair over wireless debugging with -Pair IP:port -Code 123456.'
} else {
    throw "More than one phone connected; pick one with -Device: $($phones -join ', ')"
}

Write-Host "Installing on $target ..."
& $adb -s $target install -r -d $apk.FullName
if ($LASTEXITCODE -ne 0) {
    throw 'Install failed. INSTALL_FAILED_UPDATE_INCOMPATIBLE means the installed app has another signature (e.g. a Play build): uninstall it first.'
}
& $adb -s $target shell monkey -p com.cryptok.choirscanner -c android.intent.category.LAUNCHER 1 2>&1 | Out-Null
Write-Host 'Installed and launched.'
