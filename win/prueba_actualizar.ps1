# Instala, finge que es una version vieja y comprueba el reemplazo completo (en GitHub Actions)
$ErrorActionPreference = "Stop"
$setup = (Resolve-Path dist\Zenda-Setup.exe).Path
Start-Process $setup -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART" -Wait
$root = Join-Path $env:USERPROFILE "ReelStudio"
$shell = Join-Path $root "runtime\SHELL"
$new = Get-Content $shell
$exe = Join-Path $env:LOCALAPPDATA "Programs\Reel Studio\ReelStudio.exe"
if (-not (Test-Path $exe)) { throw "no se instalo el programa" }
New-Item -ItemType Directory -Force "$root\proyectos\mio" | Out-Null
Set-Content "$root\proyectos\mio\dato.txt" "no borrar"
[IO.File]::WriteAllText($shell, "vieja")
Write-Host "antes: $new / marcada: $(Get-Content $shell)"
$py = Join-Path $root "runtime\python\python.exe"
$env:SETUP = $setup
$code = "import os,sys; sys.path.insert(0, r'$root\app'); import updater as U; f=os.environ['SETUP']; U._open=lambda *a, **k: open(f,'rb'); print(U.shell_current()); U.shell_apply({}, {'url':'','name':'Zenda-Setup.exe','size':os.path.getsize(f),'digest':''}, reopen=False)"
& $py -c $code
if ($LASTEXITCODE -ne 0) { throw "shell_apply fallo" }
for ($i = 0; $i -lt 90; $i++) { Start-Sleep 2; if ((Test-Path "$root\logs\actualizaciones.log") -and ((Get-Content -Raw "$root\logs\actualizaciones.log") -match "codigo 0")) { break } }
Get-Content "$root\logs\actualizaciones.log"
Write-Host "despues: $(Get-Content $shell)"
if ((Get-Content $shell) -ne $new) { throw "no se reemplazo" }
if ((Get-Content "$root\proyectos\mio\dato.txt") -ne "no borrar") { throw "se perdieron proyectos" }
Write-Host "ACTUALIZACION COMPLETA OK"

# Desinstalador: tiene acceso en el menu Inicio, quita el programa y conserva los proyectos
$menu = Join-Path ([Environment]::GetFolderPath("Programs")) "Desinstalar Zenda.lnk"
if (-not (Test-Path $menu)) { throw "falta el acceso al desinstalador" }
$un = Join-Path $env:LOCALAPPDATA "Programs\Reel Studio\unins000.exe"
if ((New-Object -ComObject WScript.Shell).CreateShortcut($menu).TargetPath -ne $un) { throw "el acceso no apunta al desinstalador" }
Set-Content "$root\config\ajuste.txt" "x"
$motor = Start-Process $py -ArgumentList "-c","`"import time; time.sleep(600)`"" -PassThru
Start-Process $un -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART" -Wait
for ($i = 0; $i -lt 60 -and ((Test-Path $un) -or (Test-Path "$root\runtime")); $i++) { Start-Sleep 2 }
if (-not $motor.HasExited) { throw "el motor siguio abierto" }
foreach ($x in $exe, "$root\app", "$root\runtime", $menu) { if (Test-Path $x) { throw "no se borro $x" } }
if ((Get-Content "$root\proyectos\mio\dato.txt") -ne "no borrar") { throw "el desinstalador borro proyectos" }
if (-not (Test-Path "$root\config\ajuste.txt")) { throw "borro ajustes sin preguntar" }
Write-Host "DESINSTALADOR OK"
