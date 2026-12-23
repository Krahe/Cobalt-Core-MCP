@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "GAME_RELAY_KIT=%~dp0"
if exist "%GAME_RELAY_KIT%runtime\python.exe" exit /b 0
rem Fixed PowerShell commands only. All filesystem paths are passed as data.
rem Pins match build_runtime.py. No package installer, system changes or code evaluation.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -Command ^
  "$ErrorActionPreference='Stop'; $stage=$null; $client=$null; $archives=@(); try {" ^
  "  $root=[IO.DirectoryInfo]::new($env:GAME_RELAY_KIT).FullName;" ^
  "  $dest=[IO.Path]::Combine($root,'runtime'); $cache=[IO.Path]::Combine($root,'packages');" ^
  "  if (-not [Environment]::Is64BitOperatingSystem) {throw 'Windows x64 is required.'};" ^
  "  if ([IO.DriveInfo]::new([IO.Path]::GetPathRoot($root)).DriveType -eq 'Network') {throw 'Extract the kit to a local drive.'};" ^
  "  if (Test-Path -LiteralPath $dest) {throw 'The runtime path is already in use. Extract a new copy of the kit.'};" ^
  "  if ((Test-Path -LiteralPath $cache) -and ([IO.File]::GetAttributes($cache) -band [IO.FileAttributes]::ReparsePoint)) {throw 'Use a regular local packages folder.'};" ^
  "  $pypi='https://files.pythonhosted.org/packages/';" ^
  "  $files=@(" ^
  "    @('python-3.14.11-embed-amd64.zip','52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964','https://www.python.org/ftp/python/3.14.11/')," ^
  "    @('cryptography-51.0.1-cp311-abi3-win_amd64.whl','4cff43c6fde29acf0466adca952a9be5832e08fc4486d2e2bc500578b15c4854',($pypi+'18/83/bf4889a36372945397435ab22b9129de03c8c3c6ae5f511fdb160e97797f/'))," ^
  "    @('cffi-2.1.1-cp314-cp314-win_amd64.whl','3222ba5d678f80a030e6afbcc33dc1ae5cb45facabb61cee2c7016b8432fde48',($pypi+'a7/06/1c3e01e3ba14c39f6d10bfbac52753b7e22259e38088e5cfe1d704918690/'))," ^
  "    @('pycparser-3.12-py3-none-any.whl','a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e',($pypi+'b6/ae/315bbeee126a769cbde43cf4908acb4b40408d8bf8bbf334dd7368d8dadf/'))" ^
  "  );" ^
  "  Add-Type -AssemblyName System.IO.Compression,System.IO.Compression.FileSystem,System.Net.Http;" ^
  "  Write-Host 'Game Relay requires a private copy of Python 3.14.11 and three libraries.';" ^
  "  Write-Host 'Setup checks the SHA-256 of every package and installs only inside this kit.';" ^
  "  foreach ($file in $files) {" ^
  "    $name,$expected,$base=$file; $path=[IO.Path]::Combine($cache,$name);" ^
  "    if (![IO.File]::Exists($path) -and $env:GAME_RELAY_VM_SHARE) {" ^
  "      $folder=$env:GAME_RELAY_VM_SHARE.Trim().Trim([char]34);" ^
  "      if ([IO.Path]::IsPathRooted($folder)) {$path=[IO.Path]::Combine($folder,'packages',$name)};" ^
  "    };" ^
  "    if ([IO.File]::Exists($path)) {" ^
  "      $info=[IO.FileInfo]::new($path);" ^
  "      if ($info.Length -gt 16777216 -or ($info.Attributes -band [IO.FileAttributes]::ReparsePoint)) {throw ('Invalid local package: '+$name)};" ^
  "      Write-Host 'Checking local package' $name; $bytes=[IO.File]::ReadAllBytes($path);" ^
  "    } else {" ^
  "      if ($null -eq $client) {" ^
  "        Write-Host 'Missing packages can be downloaded from www.python.org and files.pythonhosted.org (up to 17 MB).';" ^
  "        Write-Host 'For offline setup place the four original archives in the packages folder next to this file.';" ^
  "        [Console]::Write('Download missing packages now? [y/N] ');" ^
  "        if ([Console]::ReadLine() -notin @('y','yes')) {throw 'Download cancelled.'};" ^
  "        [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12;" ^
  "        $handler=[Net.Http.HttpClientHandler]::new(); $handler.AllowAutoRedirect=$false; $handler.UseCookies=$false;" ^
  "        $client=[Net.Http.HttpClient]::new($handler); $client.MaxResponseContentBufferSize=16777216;" ^
  "      };" ^
  "      Write-Host 'Downloading' $name; $bytes=$client.GetByteArrayAsync($base+$name).GetAwaiter().GetResult();" ^
  "    };" ^
  "    $sha=[Security.Cryptography.SHA256]::Create();" ^
  "    try { $hash=[BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','') } finally { $sha.Dispose() };" ^
  "    if ($hash -ne $expected) {throw ('SHA-256 mismatch for '+$name)};" ^
  "    $copy=[IO.Path]::Combine($cache,$name);" ^
  "    if (!$env:GAME_RELAY_VM_SHARE -and ![IO.File]::Exists($copy)) {" ^
  "      $null=[IO.Directory]::CreateDirectory($cache); $saved=[IO.File]::Open($copy,'CreateNew','Write','None');" ^
  "      try {$saved.Write($bytes,0,$bytes.Length)} finally {$saved.Dispose()};" ^
  "    };" ^
  "    $archives+=,[IO.MemoryStream]::new($bytes,$false);" ^
  "  };" ^
  "  $scratch=[IO.Path]::Combine($root,'.runtime-'+[guid]::NewGuid().ToString('N'));" ^
  "  $stage=New-Item -ItemType Directory -Path $scratch;" ^
  "  if ($stage.FullName -ne $scratch -or ($stage.Attributes -band [IO.FileAttributes]::ReparsePoint)) {throw 'Unexpected temporary directory.'};" ^
  "  foreach ($stream in $archives) {" ^
  "    $zip=[IO.Compression.ZipArchive]::new($stream,[IO.Compression.ZipArchiveMode]::Read);" ^
  "    try { [IO.Compression.ZipFileExtensions]::ExtractToDirectory($zip,$stage.FullName) } finally { $zip.Dispose() };" ^
  "  };" ^
  "  $exe=[IO.Path]::Combine($stage.FullName,'python.exe');" ^
  "  & $exe -I -B -X utf8 -c 'import ssl, pathlib, cffi, _cffi_backend, pycparser; from cryptography.hazmat.primitives.ciphers.aead import AESGCM';" ^
  "  if ($LASTEXITCODE -ne 0) {throw 'The private Python runtime could not start.'};" ^
  "  [IO.Directory]::Move($stage.FullName,$dest); $stage=$null; Write-Host 'Private runtime ready.';" ^
  "} catch { Write-Host 'Setup stopped.' $_.Exception.GetBaseException().Message; Write-Host 'Check the selected share or use the offline files in docs/OFFLINE.md.'; exit 1 } finally {" ^
  "  if ($client) { $client.Dispose() }; foreach ($stream in $archives) { $stream.Dispose() };" ^
  "  if ($stage -and $stage.FullName -eq $scratch -and $stage.Name -match '^\.runtime-[0-9a-f]{32}$') {" ^
  "    $stage.Refresh(); if ($stage.Exists -and -not ($stage.Attributes -band [IO.FileAttributes]::ReparsePoint)) {" ^
  "      Remove-Item -LiteralPath $stage.FullName -Recurse -Force;" ^
  "    };" ^
  "  };" ^
  "}"
if errorlevel 1 exit /b 1
if not exist "%GAME_RELAY_KIT%runtime\python.exe" exit /b 1
exit /b 0
