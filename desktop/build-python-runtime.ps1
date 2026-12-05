param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("cpu", "cuda")]
    [string]$Variant,
    [string]$OutputDirectory = (Join-Path $PSScriptRoot "runtime-dist")
)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "runtime-archive.ps1")
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Contract = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'runtime-contract.json') -Raw | ConvertFrom-Json
if ($Contract.schema -ne 1) { throw 'Unsupported runtime contract.' }
$PythonVersion = $Contract.python
$PythonArchiveName = "python-$PythonVersion-embed-amd64.zip"
$PythonArchiveUrl = "https://www.python.org/ftp/python/$PythonVersion/$PythonArchiveName"
$PythonArchiveSha256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
$TorchIndex = if ($Variant -eq "cuda") { "https://download.pytorch.org/whl/cu128" } else { "https://download.pytorch.org/whl/cpu" }
$RepoRoot = Split-Path -Parent $PSScriptRoot
$ApplicationVersion = (Get-Content -LiteralPath (Join-Path $RepoRoot "VERSION") -Raw).Trim()
if ($ApplicationVersion -notmatch "^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$") { throw "Root VERSION is missing or invalid." }
$WorkRoot = Join-Path $env:RUNNER_TEMP "clippy-python-runtime-$Variant"
$RuntimeRoot = Join-Path $WorkRoot "python"
$SitePackages = Join-Path $RuntimeRoot "Lib\site-packages"
$ArchiveName = "clippy-python-$Variant.zip"
$ArchivePath = Join-Path $OutputDirectory $ArchiveName

if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw "A CI Python 3.12 interpreter is required." }
$BuildPython = (& python --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $BuildPython -notmatch "^Python 3\.12\.") { throw "Runtime packaging requires Python 3.12. Found: $BuildPython" }

if (Test-Path $WorkRoot) { Remove-Item $WorkRoot -Recurse -Force }
New-Item -ItemType Directory -Path $WorkRoot, $OutputDirectory -Force | Out-Null
Get-ChildItem -LiteralPath $OutputDirectory -File -Filter "clippy-python-$Variant*" -ErrorAction SilentlyContinue | Remove-Item -Force
$PythonArchive = Join-Path $WorkRoot $PythonArchiveName
Write-Host "Downloading official CPython $PythonVersion embeddable distribution..."
Invoke-WebRequest -Uri $PythonArchiveUrl -OutFile $PythonArchive -UseBasicParsing
$ActualPythonHash = (Get-FileHash -LiteralPath $PythonArchive -Algorithm SHA256).Hash.ToLowerInvariant()
if ($ActualPythonHash -ne $PythonArchiveSha256) { throw "Official CPython archive SHA-256 mismatch." }

Expand-Archive -LiteralPath $PythonArchive -DestinationPath $RuntimeRoot
$PythonPth = Join-Path $RuntimeRoot "python312._pth"
if (-not (Test-Path $PythonPth)) { throw "Official CPython archive is missing python312._pth." }
[System.IO.File]::WriteAllLines($PythonPth, @("python312.zip", ".", "Lib", "Lib\site-packages", "../../app/current", "import site"), [System.Text.Encoding]::ASCII)
New-Item -ItemType Directory -Path $SitePackages -Force | Out-Null

# CI's Python/pip installs wheels directly into the final runtime. The shipped
# runtime contains no package-manager bootstrap and never runs pip for users.
Write-Host "Installing pinned $Variant Python dependencies..."
& python -m pip install --disable-pip-version-check --no-warn-script-location --prefer-binary --target $SitePackages --index-url "https://pypi.org/simple" --extra-index-url $TorchIndex -r (Join-Path $RepoRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Could not install pinned $Variant Python dependencies." }

# The bgutil 1.3.2 wheel registers both HTTP and script PO-token providers.
# Clippy runs its persistent, supervised local HTTP server, so remove only the
# script provider module: its discovery check spawns Node with a fixed 15s
# timeout and can abort yt-dlp initialization before HTTP mode is selected.
$bgutilPluginRoot = Join-Path $SitePackages "yt_dlp_plugins\extractor"
$bgutilSharedPlugin = Join-Path $bgutilPluginRoot "getpot_bgutil.py"
$bgutilHttpPlugin = Join-Path $bgutilPluginRoot "getpot_bgutil_http.py"
$bgutilScriptPlugin = Join-Path $bgutilPluginRoot "getpot_bgutil_script.py"
foreach ($requiredPlugin in @($bgutilSharedPlugin, $bgutilHttpPlugin, $bgutilScriptPlugin)) {
    if (-not (Test-Path -LiteralPath $requiredPlugin -PathType Leaf)) {
        throw "The pinned bgutil provider wheel is missing an expected plugin module: $requiredPlugin"
    }
}
Remove-Item -LiteralPath $bgutilScriptPlugin -Force

# The upstream HTTP provider otherwise treats its default 127.0.0.1:4416 URL
# as enabled even when Clippy's optional server did not start. In the managed
# desktop runtime, require the explicit base_url extractor argument that the
# supervisor supplies only after its local service passed /ping and version
# verification. This prevents accidental calls to an unrelated process on
# the upstream default port when Clippy is running in degraded mode.
$bgutilHttpSource = [IO.File]::ReadAllText($bgutilHttpPlugin)
$normalizedBgutilHttpSource = $bgutilHttpSource.Replace("`r`n", "`n")
$httpAvailabilityBlock = "    def is_available(self):`n        return self._server_available or self._last_server_check + 60 < int(time.time())`n"
$httpAvailabilityReplacement = @'
    def is_available(self):
        if not self._configuration_arg('base_url', default=[None])[0]:
            return False
        return self._server_available or self._last_server_check + 60 < int(time.time())
'@
$availabilityMatches = ([regex]::Matches(
    $normalizedBgutilHttpSource,
    [regex]::Escape($httpAvailabilityBlock)
)).Count
if ($availabilityMatches -ne 1) {
    throw "Pinned bgutil HTTP plugin availability source changed. Refusing to package an unreviewed default-port behavior."
}
$patchedBgutilHttpSource = $normalizedBgutilHttpSource.Replace(
    $httpAvailabilityBlock,
    $httpAvailabilityReplacement + "`n"
)
if ($patchedBgutilHttpSource -notmatch "if not self\._configuration_arg\('base_url'") {
    throw "bgutil HTTP provider explicit-base_url guard did not pass its source assertion."
}
[IO.File]::WriteAllText(
    $bgutilHttpPlugin,
    $patchedBgutilHttpSource,
    [Text.UTF8Encoding]::new($false)
)

$bgutilPyCache = Join-Path $bgutilPluginRoot "__pycache__"
if (Test-Path -LiteralPath $bgutilPyCache -PathType Container) {
    Get-ChildItem -LiteralPath $bgutilPyCache -Filter "getpot_bgutil_script.*.pyc" -File |
        Remove-Item -Force
}

$StagedPython = Join-Path $RuntimeRoot "python.exe"
$VersionCheck = (& $StagedPython --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $VersionCheck -ne "Python $PythonVersion") { throw "Packaged Python failed version check: $VersionCheck" }
$ImportCheck = "import torch, torchvision, fastapi, uvicorn, faster_whisper, scenedetect, ultralytics, mediapipe, av, streamlink, keyring, importlib.util; from keyring.backends.Windows import WinVaultKeyring; from yt_dlp_plugins.extractor.getpot_bgutil_http import BgUtilHTTPPTP; import yt_dlp_plugins.extractor.getpot_bgutil; import yt_dlp_plugins.extractor.getpot_bgutil_http; assert WinVaultKeyring; assert av.__version__ == '18.1.0', 'Expected PyAV 18.1.0 for faster-whisper 1.2.1; found ' + av.__version__; assert importlib.util.find_spec('yt_dlp_plugins.extractor.getpot_bgutil_http') is not None; assert importlib.util.find_spec('yt_dlp_plugins.extractor.getpot_bgutil_script') is None, 'The timeout-prone script provider must not be packaged in the managed desktop runtime'; assert not BgUtilHTTPPTP(None, None, {}).is_available(), 'HTTP provider must be disabled when Clippy has no verified base URL'; assert BgUtilHTTPPTP(None, None, {'base_url': ['http://127.0.0.1:4416']}).is_available(), 'HTTP provider must activate when Clippy supplies a base URL'; print('bgutil HTTP-only, explicitly enabled provider OK'); print('torch=' + torch.__version__); print('av=' + av.__version__); print('streamlink=' + getattr(streamlink, '__version__', 'installed')); print('keyring_windows_backend=' + WinVaultKeyring.__name__); print('cuda_build=' + str(torch.version.cuda)); print('cuda_available=' + str(torch.cuda.is_available()))"
& $StagedPython -c $ImportCheck
if ($LASTEXITCODE -ne 0) { throw "Packaged Python failed dependency import or PyAV compatibility validation." }

# Exercise the FaceDetection API and model that the clip pipeline initializes.
$FaceDetectionCheck = @"
import mediapipe as mp
import numpy as np

with mp.solutions.face_detection.FaceDetection(model_selection=1, min_detection_confidence=0.5) as detector:
    result = detector.process(np.zeros((128, 128, 3), dtype=np.uint8))
    assert not result.detections, "Unexpected face in a blank frame"
print("MediaPipe face detection graph OK")
"@
& $StagedPython -c $FaceDetectionCheck
if ($LASTEXITCODE -ne 0) { throw "Packaged Python failed the MediaPipe face detection smoke test." }

# Exercise the exact faster-whisper audio decoder call that previously failed
# when pip resolved PyAV 19. This catches API drift before the runtime ships.
$WhisperDecodeCheck = @'
import os, tempfile, wave
import av
from faster_whisper.audio import decode_audio

assert av.__version__ == "18.1.0", f"Unexpected PyAV version: {av.__version__}"
fd, path = tempfile.mkstemp(suffix=".wav")
os.close(fd)
try:
    with wave.open(path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 16000)
    audio = decode_audio(path)
    assert len(audio) == 16000, f"Unexpected decoded sample count: {len(audio)}"
    print(f"faster-whisper audio decoder OK with PyAV {av.__version__}")
finally:
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
'@
& $StagedPython -c $WhisperDecodeCheck
if ($LASTEXITCODE -ne 0) { throw "Packaged Python failed the faster-whisper/PyAV audio decoder smoke test." }
if ($Variant -eq "cuda") {
    & $StagedPython -c "import torch; assert torch.version.cuda is not None and torch.version.cuda.startswith('12.8'), 'CUDA 12.8 PyTorch wheel was not selected'"
    if ($LASTEXITCODE -ne 0) { throw "CUDA package does not contain the required CUDA 12.8 PyTorch build." }
    # Windows PyTorch CUDA wheels bundle the CUDA runtime DLLs in torch\lib.
    # The Linux nvidia-* package directory layout does not apply to this wheel.
    $CudaDllDirectory = Join-Path $SitePackages "torch\lib"
    $RequiredCudaDlls = @(
        (Join-Path $CudaDllDirectory "cublas64_12.dll"),
        (Join-Path $CudaDllDirectory "cudnn64_9.dll"),
        (Join-Path $CudaDllDirectory "cudart64_12.dll")
    )
    foreach ($dll in $RequiredCudaDlls) {
        if (-not (Test-Path -LiteralPath $dll -PathType Leaf)) {
            throw "CUDA runtime is missing a required DLL for faster-whisper/PyTorch: $dll"
        }
    }
} else {
    & $StagedPython -c "import torch; assert torch.version.cuda is None, 'CPU package unexpectedly contains a CUDA build'"
    if ($LASTEXITCODE -ne 0) { throw "CPU package unexpectedly resolved a CUDA-enabled PyTorch wheel." }
}

# Confirm the package remains functional after relocation.
$RelocatedRoot = Join-Path $WorkRoot "relocated"
Move-Item -LiteralPath $RuntimeRoot -Destination $RelocatedRoot
$RelocatedPython = Join-Path $RelocatedRoot "python.exe"
& $RelocatedPython -c "import sys, torch, fastapi; print(sys.executable); print(torch.__version__)"
if ($LASTEXITCODE -ne 0) { throw "Packaged Python failed its relocation test." }

if (Test-Path $ArchivePath) { Remove-Item $ArchivePath -Force }
$Tar = Get-Command "tar.exe" -ErrorAction SilentlyContinue
if (-not $Tar) { throw "Windows tar.exe is required to archive the Python runtime." }
$Items = @(Get-ChildItem -LiteralPath $RelocatedRoot -Force | ForEach-Object { $_.Name })
& $Tar.Path -a -c -f $ArchivePath -C $RelocatedRoot @Items
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $ArchivePath)) { throw "Could not create $ArchiveName (tar exit $LASTEXITCODE)." }

$ArchiveBytes = (Get-Item -LiteralPath $ArchivePath).Length
$Hash = (Get-FileHash -LiteralPath $ArchivePath -Algorithm SHA256).Hash.ToLowerInvariant()
if ($ArchiveBytes -lt 2GB) {
    Set-Content -LiteralPath "$ArchivePath.sha256" -Value "$Hash  $ArchiveName" -Encoding ascii
}

# Produce the versioned manifest and release-safe assets. CUDA is split as
# raw byte ranges; CI reconstructs and verifies the original archive exactly.
$RuntimeManifest = New-ClippyRuntimeArchiveManifest -ArchivePath $ArchivePath -OutputDirectory $OutputDirectory -Variant $Variant -ApplicationVersion $ApplicationVersion
$ValidationArchive = Join-Path $OutputDirectory "clippy-python-$Variant.validation.zip"
Join-ClippyRuntimeArchiveParts -Manifest $RuntimeManifest -PartsDirectory $OutputDirectory -Destination $ValidationArchive | Out-Null

# Validate the exact reconstructed compressed artifact that users will receive.
$ArchiveTestRoot = Join-Path $WorkRoot "archive-test"
Expand-Archive -LiteralPath $ValidationArchive -DestinationPath $ArchiveTestRoot -Force
$ArchiveTestPython = Join-Path $ArchiveTestRoot "python.exe"
& $ArchiveTestPython -c $ImportCheck
if ($LASTEXITCODE -ne 0) { throw "Reconstructed runtime archive failed dependency import or PyAV compatibility validation." }
& $ArchiveTestPython -c $FaceDetectionCheck
if ($LASTEXITCODE -ne 0) { throw "Reconstructed runtime archive failed the MediaPipe face detection smoke test." }
& $ArchiveTestPython -c $WhisperDecodeCheck
if ($LASTEXITCODE -ne 0) { throw "Reconstructed runtime archive failed the faster-whisper/PyAV audio decoder smoke test." }
Remove-Item -LiteralPath $ValidationArchive -Force

Write-Host "Runtime archive: $ArchiveName"
Write-Host "SHA-256: $Hash"
Write-Host "Size: $([math]::Round($ArchiveBytes / 1GB, 2)) GiB"
Write-Host "Manifest: $(Join-Path $OutputDirectory "clippy-python-$Variant.manifest.json")"
Write-Host "Release parts: $($RuntimeManifest.partCount)"
