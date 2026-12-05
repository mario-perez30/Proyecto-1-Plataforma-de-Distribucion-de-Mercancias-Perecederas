param(
    [switch]$SincronizarDemo,
    [switch]$SolicitarClave,
    [switch]$Compilar,
    [ValidateRange(1, 65535)][int]$PuertoWeb = 8082
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'Falta .venv. Ejecuta python -m venv .venv y luego .\.venv\Scripts\python.exe -m pip install -r requirements.txt.'
}

Push-Location -LiteralPath $PSScriptRoot
$claveAnterior = $env:BDIA_PASSWORD
try {
    if ($Compilar -or -not (Test-Path -LiteralPath 'frontend/dist/index.html')) {
        $pnpm = Get-Command pnpm.cmd -ErrorAction SilentlyContinue
        if (-not $pnpm) { throw 'Instala pnpm 11 y abre una nueva terminal antes de compilar el frontend.' }
        & $pnpm.Source --dir frontend install --frozen-lockfile
        if ($LASTEXITCODE -ne 0) { throw 'No se pudieron instalar las dependencias del frontend.' }
        & $pnpm.Source --dir frontend build
        if ($LASTEXITCODE -ne 0) { throw 'No se pudo compilar el frontend.' }
    }

    if ($SolicitarClave) {
        $clave = Read-Host 'Clave de MySQL' -AsSecureString
        $puntero = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($clave)
        try { $env:BDIA_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($puntero) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($puntero); $clave.Dispose() }
    }

    $comando = @('-m', 'tools.sincronizar_demo_routepulse')
    if ($SincronizarDemo) { $comando += '--aplicar' }
    & $python @comando
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo validar la base de datos configurada.' }

    & $python -m flask --app webapp run --host 127.0.0.1 --port $PuertoWeb
    if ($LASTEXITCODE -ne 0) { throw "RoutePulse no pudo iniciarse en el puerto $PuertoWeb." }
}
finally {
    $env:BDIA_PASSWORD = $claveAnterior
    Pop-Location
}
