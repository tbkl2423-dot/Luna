# Instala Luna en esta computadora. Clic derecho -> "Ejecutar con PowerShell", o:
#   powershell -ExecutionPolicy Bypass -File <disco>:\Luna\Instalar\Instalar-Luna.ps1
# o desde GitHub (README.md). Se puede repetir sin dañar nada.
#
# 2026-12-20 (prueba en otra PC con Windows 11 LTSC). Usuario: "la pantalla de carga de luna se supone que sale desde
# que pones el código de instalación en la terminal y todo lo que pregunta debe ser en la misma ventana de carga ...
# luna debe ser capaz de descargar todo y configurar todo desde la descarga".
# Cómo funciona:
#   - Esta ventana (sin permisos de administrador) muestra la pantalla de carga desde el primer segundo y contesta
#     las preguntas. Habla con los otros procesos por %LOCALAPPDATA%\Luna\instalacion\avance.json.
#   - -Descargar: baja Luna de GitHub (proceso oculto, con la sesión de gh del usuario).
#   - -Trabajador: hace todo lo demás como administrador, oculto (Python, entornos, comandos, primer arranque).
#     Su registro completo queda en %LOCALAPPDATA%\Luna\instalacion\instalacion.log.
#   - -SoloPantalla: solo la pantalla (la abre `luna primer-arranque`).
param(
    [switch]$DesdeGitHub,
    [switch]$Descargar,
    [switch]$Trabajador,
    [switch]$SoloPantalla,
    [string]$Estado,
    [string]$Destino,
    [string]$Gh,
    [int]$Vigilar
)

$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$repo = 'tbkl2423-dot/Luna'
$INST = Join-Path $env:LOCALAPPDATA 'Luna\instalacion'
if (-not $Estado) { $Estado = Join-Path $INST 'avance.json' }
$Respuesta = [IO.Path]::ChangeExtension($Estado, '.respuesta.json')
$Vivo = [IO.Path]::ChangeExtension($Estado, '.vivo')
$Log = Join-Path $INST 'instalacion.log'
$utf8 = New-Object Text.UTF8Encoding $false

function Write-Avance([double]$Pct, [string]$Paso, [string]$Detalle = '', [switch]$Fin, $Final = $null) {
    $d = [ordered]@{ fase = 'preparar'; pct = [int]$Pct; eta_s = $null; paso = $Paso; detalle = $Detalle
                     aviso = ''; fin = [bool]$Fin; pregunta = $null; final = $Final }
    $tmp = [IO.Path]::ChangeExtension($Estado, '.ps.tmp')
    [IO.File]::WriteAllText($tmp, ($d | ConvertTo-Json -Depth 6 -Compress), $utf8)
    Move-Item -LiteralPath $tmp -Destination $Estado -Force
}

function Read-Avance {
    try { return [IO.File]::ReadAllText($Estado, $utf8) | ConvertFrom-Json } catch { return $null }
}

function Stop-ConError([string]$Texto) {
    Write-Avance 0 'No se pudo instalar Luna' -Fin -Final ([ordered]@{ ok = $false; fallos = @($Texto); texto = $Texto })
}

# ============================================================================ antes de bajar nada
# 2026-12-22, usuario: "verifica que las computadoras sin Python, Ollama, modelos y programas puedan descargarlo antes de
# descargar el entorno de Luna". Medido: modelos 21 GB, librerías 3 GB, Ollama 5 GB, más drivers, programas y temporales.
$GB_LUNA = 28
$GB_WINDOWS = 10

function Get-Libre([string]$Ruta) {
    try { return [Math]::Floor((New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($Ruta))).AvailableFreeSpace / 1GB) } catch { return $null }
}

function Test-Sitio([string]$Url) {
    # Cualquier respuesta del servidor vale (también un 403 o un 404): se comprueba que la PC llega a él.
    foreach ($i in 1..3) {
        try {
            $q = [Net.HttpWebRequest]::Create($Url); $q.Method = 'HEAD'; $q.UserAgent = 'Luna'; $q.Timeout = 15000
            $q.GetResponse().Close()
            return $true
        } catch {
            $e = $_.Exception
            while ($e -and -not ($e -is [Net.WebException])) { $e = $e.InnerException }
            if ($e -and $e.Response) { $e.Response.Close(); return $true }
            if ($i -lt 3) { Start-Sleep 2 }
        }
    }
    return $false
}

function Get-Impedimentos([string]$Destino, $Sitios = $null) {
    $mal = @()
    $modelos = (Test-Path (Join-Path $Destino 'Modelos\manifests')) -or (Test-Path (Join-Path $env:USERPROFILE '.ollama\models\manifests'))
    $ollama = (Get-Command ollama.exe -ErrorAction SilentlyContinue) -or (Test-Path "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe") -or
              (Test-Path (Join-Path $Destino 'Programas\Ollama\ollama.exe'))
    if (-not $modelos) {  # si ya tiene los modelos es una actualización: casi no ocupa más
        $raiz = [IO.Path]::GetPathRoot($Destino); $sistema = "$env:SystemDrive\"
        $piden = if ($raiz -eq $sistema) { @{ $raiz = $GB_LUNA + $GB_WINDOWS } } else { @{ $raiz = $GB_LUNA; $sistema = $GB_WINDOWS } }
        foreach ($u in $piden.Keys) {
            $libre = Get-Libre $u
            if ($null -ne $libre -and $libre -lt $piden[$u]) { $mal += "En $u hay $libre GB libres y Luna necesita $($piden[$u]) GB" }
        }
    }
    if ($null -eq $Sitios) {
        $Sitios = [ordered]@{ 'las librerías de Python (pypi.org)' = 'https://pypi.org/simple/pip/' }
        $Sitios['los archivos de Python (files.pythonhosted.org)'] = 'https://files.pythonhosted.org/'
        if (-not (Test-Path "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe") -and -not (Test-Path 'C:\Program Files\Python312\python.exe')) {
            $Sitios['Python (python.org)'] = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'
        }
        if (-not $ollama) { $Sitios['Ollama (ollama.com)'] = 'https://ollama.com/download/OllamaSetup.exe' }
        if (-not $modelos) { $Sitios['los modelos de IA (registry.ollama.ai)'] = 'https://registry.ollama.ai/v2/library/bge-m3/manifests/latest' }
        $Sitios['los programas (github.com)'] = 'https://api.github.com/'
    }
    foreach ($s in $Sitios.Keys) { if (-not (Test-Sitio $Sitios[$s])) { $mal += "Esta PC no puede llegar a $s" } }
    return $mal
}

# ============================================================================ descarga (sin administrador)
if ($Descargar) {
    $temporal = $null
    New-Item -ItemType Directory -Force $INST | Out-Null
    try { Start-Transcript -Path $Log -Append | Out-Null } catch { }  # si falla la descarga también hay registro
    try {
        $carpetaActual = Split-Path -Parent $Destino
        $temporal = Join-Path $INST ('descarga-' + [guid]::NewGuid().ToString('N'))
        $zip = Join-Path $temporal 'Luna.zip'
        $archivos = Join-Path $temporal 'archivos'
        New-Item -ItemType Directory -Path $archivos -Force | Out-Null
        Write-Avance 0 'Revisando que tu PC pueda descargar todo' 'Espacio libre, Python, Ollama, modelos y programas'
        $impide = @(Get-Impedimentos $Destino)
        if ($impide.Count) {
            throw ("todavía no se bajó ni se cambió nada, porque la instalación no iba a terminar. " + ($impide -join '. ') +
                   '. Libera espacio o revisa tu internet (red de escuela o trabajo, VPN, antivirus) y vuelve a pegar la línea.')
        }
        Write-Avance 1 'Conectando con GitHub'
        # 2026-12-20, usuario: "que cualquier persona con el link, tenga o no cuenta, pueda descargar Luna": el
        # repositorio es público y se baja sin cuenta. Con GitHub CLI y sesión (-Gh) se usa su token (sirve también
        # si el repositorio vuelve a ser privado).
        $token = $null
        if ($Gh -and (Test-Path -LiteralPath $Gh)) {
            # 2026-12-21: gh avisa por stderr que su sesión vence y, con EAP=Stop, eso cortaba la descarga. El repositorio
            # es público: si gh falla por lo que sea, se baja sin token.
            $previo = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
            try {
                $token = & $Gh auth token --hostname github.com 2>$null | Where-Object { $_ -is [string] -and $_ -match '^[A-Za-z0-9_]{20,}$' } | Select-Object -Last 1
                if ($LASTEXITCODE -ne 0) { $token = $null }
            } catch { $token = $null } finally { $ErrorActionPreference = $previo }
        }
        if ($token) {
            $req = [Net.HttpWebRequest]::Create("https://api.github.com/repos/$repo/zipball/main")
            $req.Headers.Add('Authorization', "Bearer $token")
            $req.Accept = 'application/vnd.github+json'
        } else {
            $req = [Net.HttpWebRequest]::Create("https://codeload.github.com/$repo/zip/refs/heads/main")
        }
        $req.UserAgent = 'Luna'
        $token = $null
        try { $res = $req.GetResponse() } catch {
            throw "No pude bajar Luna de GitHub ($($_.Exception.InnerException.Message)). Revisa tu internet."
        }
        $entrada = $res.GetResponseStream()
        $salida = [IO.File]::Create($zip)
        try {
            $buf = New-Object byte[] (1MB); $hecho = 0; $inicio = Get-Date; $ultimo = Get-Date
            while (($n = $entrada.Read($buf, 0, $buf.Length)) -gt 0) {
                $salida.Write($buf, 0, $n); $hecho += $n
                if (((Get-Date) - $ultimo).TotalMilliseconds -gt 400) {
                    $ultimo = Get-Date
                    $vel = $hecho / [Math]::Max(0.1, ((Get-Date) - $inicio).TotalSeconds) / 1MB
                    Write-Avance 3 'Descargando Luna desde GitHub' ('{0:N0} MB · {1:N1} MB/s' -f ($hecho / 1MB), $vel)
                }
            }
        } finally { $salida.Close(); $entrada.Close(); $res.Close() }
        Write-Avance 6 'Descomprimiendo Luna'
        & tar.exe -xf $zip -C $archivos --strip-components 1
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $archivos 'Instalar\Instalar-Luna.ps1'))) {
            throw 'La descarga de GitHub no contiene el instalador de Luna.'
        }
        if (Test-Path -LiteralPath $Destino) {
            # 2026-12-20: antes se cortaba ("Ya existe una carpeta Luna"). Si es Luna, se actualiza el código y se
            # conservan tus datos, modelos, programas, entornos y config.json.
            if (-not (Test-Path -LiteralPath (Join-Path $Destino 'Instalar\Instalar-Luna.ps1'))) {
                throw "Ya existe $Destino y no es una carpeta de Luna. Muévela o abre PowerShell en otra carpeta."
            }
            Write-Avance 8 'Actualizando el código de Luna (tus datos se conservan)'
            $fuera = @('Datos', 'Modelos', 'Programas', 'Fuentes', 'Respaldos', 'Sistema\.venv', 'Sistema\.venv-extras') |
                ForEach-Object { Join-Path $archivos $_ }
            & robocopy.exe $archivos $Destino /E /NFL /NDL /NJH /NJS /NP /XD @fuera /XF (Join-Path $archivos 'Sistema\config.json') | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "No pude copiar el código nuevo a $Destino (robocopy $LASTEXITCODE)." }
        } else {
            if ((Split-Path -Parent $Destino) -ne $carpetaActual) { throw 'El destino está fuera de la carpeta de instalación.' }
            [IO.Directory]::Move($archivos, $Destino)
        }
        Remove-Item -LiteralPath $temporal -Recurse -Force -ErrorAction SilentlyContinue
        Write-Avance 9 'Luna descargada'
        exit 0
    } catch {
        Stop-ConError "No pude descargar Luna: $($_.Exception.Message)"
        if ($temporal) { Remove-Item -LiteralPath $temporal -Recurse -Force -ErrorAction SilentlyContinue }
        exit 1
    }
}

# ============================================================================ trabajador (administrador, oculto)
if ($Trabajador) {
    New-Item -ItemType Directory -Force $INST | Out-Null
    try { Start-Transcript -Path $Log -Append | Out-Null } catch { }
    try {  # también aquí: si cierras la pantalla, la PC sigue sin apagar la pantalla ni suspenderse hasta terminar
        Add-Type -Namespace Luna -Name Energia -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
        [void][Luna.Energia]::SetThreadExecutionState([uint32]'0x80000003')
    } catch { }
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    $OutputEncoding = [Text.Encoding]::UTF8
    $env:PYTHONIOENCODING = 'utf-8'
    $codigo = 1
    try {
        $L = $Destino
        $S = Join-Path $L 'Sistema'
        Write-Host "Luna en $L"

        # 1. Python 3.12 (sin winget: el instalador oficial de python.org, con su firma revisada).
        function Find-Python {
            foreach ($c in @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", 'C:\Program Files\Python312\python.exe')) {
                if (Test-Path $c) { return $c }
            }
            if (Get-Command py.exe -ErrorAction SilentlyContinue) {
                # En PS 5.1 el texto de error de un programa con EAP=Stop corta el script: aquí no debe.
                $ErrorActionPreference = 'Continue'
                $r = & py.exe -3.12 -c 'import sys; print(sys.executable)' 2>$null
                if ($LASTEXITCODE -eq 0 -and $r) { return "$r".Trim() }
            }
            return $null
        }
        Write-Avance 10 'Buscando Python 3.12'
        $python = Find-Python
        if (-not $python) {
            if (Get-Command winget.exe -ErrorAction SilentlyContinue) {
                Write-Avance 10 'Instalando Python 3.12 (winget)'
                $ErrorActionPreference = 'Continue'
                & winget.exe install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements | Out-Host
                $ErrorActionPreference = 'Stop'
                $python = Find-Python
            }
            if (-not $python) {
                # 3.12.10 es el último 3.12 con instalador .exe (lo que sigue de la 3.12 es solo código fuente).
                Write-Avance 10 'Descargando Python 3.12 de python.org'
                $exe = Join-Path $INST 'python-3.12.10-amd64.exe'
                Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $exe
                $firma = Get-AuthenticodeSignature -LiteralPath $exe
                if ($firma.Status -ne 'Valid' -or $firma.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
                    throw "El instalador de Python no trae la firma de la Python Software Foundation ($($firma.Status))."
                }
                Write-Avance 10 'Instalando Python 3.12'
                $p = Start-Process -FilePath $exe -ArgumentList '/quiet', 'InstallAllUsers=0', 'PrependPath=1', 'Include_launcher=1', 'Include_test=0' -Wait -PassThru
                if ($p.ExitCode -ne 0) { throw "El instalador de Python terminó con el código $($p.ExitCode)." }
                $python = Find-Python
            }
            if (-not $python) { throw 'No pude instalar Python 3.12.' }
        }

        # 2. Entornos de Luna: se usan los que vienen; si no sirven en esta PC, se crean de nuevo.
        function Repair-Venv($carpeta, $requisitos, $prueba, $pct, $nombre) {
            $exe = Join-Path $carpeta 'Scripts\python.exe'
            $ErrorActionPreference = 'Continue'
            if (Test-Path $exe) {
                & $exe -c $prueba 2>$null | Out-Null
                if ($LASTEXITCODE -eq 0) { Write-Host "  $carpeta sirve."; return }
            }
            Write-Avance $pct "Preparando $nombre" 'Creando el entorno de Python'
            & $python -m venv --clear $carpeta | Out-Host
            if ($LASTEXITCODE -ne 0) { throw "No pude crear $carpeta." }
            & $exe -m pip install --upgrade pip --progress-bar off | Out-Host
            if ($LASTEXITCODE -ne 0) { throw "No pude actualizar pip en $carpeta." }
            & $exe -m pip install -r $requisitos --progress-bar off 2>&1 | ForEach-Object {
                $linea = "$_"
                Write-Host $linea
                if ($linea -match '^(Collecting|Downloading|Installing collected packages:?)\s*(\S*)') {
                    Write-Avance $pct "Preparando $nombre" ("$($Matches[1]) $($Matches[2])").Trim()
                }
            }
            if ($LASTEXITCODE -ne 0) { throw "No pude instalar las dependencias de $carpeta." }
        }
        $env:PYTHONPATH = $S
        Push-Location $S
        Repair-Venv (Join-Path $S '.venv') (Join-Path $S 'requirements.txt') 'import luna.nucleo, psutil, filelock' 11 'Luna'
        try {
            Repair-Venv (Join-Path $S '.venv-extras') (Join-Path $L 'Instalar\requirements-extras.txt') 'import docling, crawl4ai' 12 'lectura de documentos e internet (unos 1.8 GB)'
        } catch { Write-Host "  .venv-extras (luna lee / luna investiga) no se pudo preparar: $_" }
        Pop-Location

        # 3. Comandos `luna` e `ia` en la consola.
        Write-Avance 13 'Creando los comandos luna e ia'
        $bin = Join-Path $env:USERPROFILE '.local\bin'
        New-Item -ItemType Directory -Force $bin | Out-Null
        $cmd = "@echo off`r`nset PYTHONIOENCODING=utf-8`r`nset PYTHONPATH=$S`r`nif `"%~1`"==`"`" goto consola`r`n" +
               "`"$S\.venv\Scripts\python.exe`" -m luna %*`r`nexit /b %errorlevel%`r`n:consola`r`n" +
               "`"$S\.venv\Scripts\python.exe`" -m luna consola`r`n"
        foreach ($n in 'luna', 'ia') { [IO.File]::WriteAllText((Join-Path $bin "$n.cmd"), $cmd) }
        $path = [Environment]::GetEnvironmentVariable('Path', 'User')
        $partes = @($path -split ';' | Where-Object { $_ })
        if ($partes -notcontains $bin) { $partes += $bin }
        [Environment]::SetEnvironmentVariable('Path', ($partes -join ';'), 'User')

        # 4. Los modelos de Ollama van en Luna\Modelos, salvo que esta PC ya tenga los suyos en ~\.ollama.
        $modelos = Join-Path $L 'Modelos'
        $propios = Join-Path $env:USERPROFILE '.ollama\models\manifests'
        if ((Test-Path (Join-Path $modelos 'manifests')) -or -not (Test-Path $propios)) {
            New-Item -ItemType Directory -Force $modelos | Out-Null
            [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $modelos, 'User')
            $env:OLLAMA_MODELS = $modelos
        }

        # 5. El primer arranque de Luna: escribe el avance y las preguntas en el mismo avance.json.
        Write-Avance 14 'Luna empieza a conocer tu equipo'
        $env:LUNA_AVANCE = $Estado
        Push-Location $S
        $ErrorActionPreference = 'Continue'
        & (Join-Path $S '.venv\Scripts\python.exe') -m luna.primer_arranque 2>&1 | ForEach-Object { Write-Host "$_" }
        $codigo = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        Pop-Location
        $fin = Read-Avance
        if (-not $fin -or -not $fin.fin) {
            Stop-ConError "Luna se cerró a medias (código $codigo). Registro: $Log"
        }
    } catch {
        Write-Host "ERROR: $($_.Exception.Message)"
        Stop-ConError $_.Exception.Message
        $codigo = 1
    }
    try { Stop-Transcript | Out-Null } catch { }
    exit $codigo
}

# ============================================================================ la pantalla de carga
New-Item -ItemType Directory -Force $INST | Out-Null
$sinPantalla = $false
try {
    Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Drawing, System.Windows.Forms
} catch { $sinPantalla = $true }

if (-not $SoloPantalla) {
    foreach ($f in @($Estado, $Respuesta, $Vivo)) { Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue }
    Write-Avance 0 'Preparando la instalación de Luna'
    # Este mismo script, en un archivo: los procesos ocultos lo necesitan (desde GitHub llega como texto).
    if ($PSCommandPath) {
        $copia = $PSCommandPath
    } else {
        $copia = Join-Path $INST 'Instalar-Luna.ps1'
        [IO.File]::WriteAllText($copia, $MyInvocation.MyCommand.ScriptBlock.ToString(), (New-Object Text.UTF8Encoding $true))
    }
    if ($DesdeGitHub) {
        # 2026-12-21: una consola de administrador abre en System32 y Luna quedó instalada ahí.
        $aqui = (Get-Location).ProviderPath
        if ("$aqui\".StartsWith("$($env:SystemRoot.TrimEnd('\'))\", [StringComparison]::OrdinalIgnoreCase)) { $aqui = $env:USERPROFILE }
        $Destino = Join-Path $aqui 'Luna'
        if (-not $Gh) { $Gh = (Get-Command gh -ErrorAction SilentlyContinue).Source }  # opcional: sin él baja sin cuenta
    } else {
        $Destino = Split-Path -Parent $PSScriptRoot
    }
}

$script:fase = if ($SoloPantalla) { 'luna' } elseif ($DesdeGitHub) { 'descargar' } else { 'trabajar' }
$script:proceso = $null

function Start-Oculto([string[]]$Argumentos, [switch]$Admin) {
    $lista = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$copia`"") + $Argumentos +
             @('-Estado', "`"$Estado`"", '-Destino', "`"$Destino`"")
    if ($Admin) {
        # conhost --headless: Windows Terminal ignora -WindowStyle Hidden y se vería una consola.
        return Start-Process conhost.exe -Verb RunAs -WindowStyle Hidden -PassThru -ArgumentList (
            @('--headless', 'powershell.exe') + $lista -join ' ')
    }
    return Start-Process powershell.exe -WindowStyle Hidden -PassThru -ArgumentList ($lista -join ' ')
}

function Start-Siguiente {
    try {
        if ($script:fase -eq 'descargar') {
            $script:proceso = Start-Oculto $(if ($Gh) { @('-Descargar', '-Gh', "`"$Gh`"") } else { @('-Descargar') })
        } elseif ($script:fase -eq 'trabajar') {
            Write-Avance 9 'Acepta el aviso de administrador de Windows'
            $script:proceso = Start-Oculto @('-Trabajador') -Admin
        }
    } catch {
        Stop-ConError 'No se dio el permiso de administrador: Luna lo necesita para instalar drivers, tareas y programas.'
        $script:proceso = $null
    }
}

# ---------------------------------------------------------------- sin WPF: en la consola
if ($sinPantalla) {
    if ($SoloPantalla) { exit 0 }
    Start-Siguiente
    while ($true) {
        Start-Sleep -Seconds 2
        $d = Read-Avance
        if ($d) { Write-Host ("{0,3}% {1} {2}" -f $d.pct, $d.paso, $d.detalle) }
        if ($d -and $d.fin) { break }
        if ($script:proceso -and $script:proceso.HasExited) {
            if ($script:fase -eq 'descargar' -and $script:proceso.ExitCode -eq 0) { $script:fase = 'trabajar'; Start-Siguiente }
            elseif (-not (Read-Avance).fin) { Stop-ConError "El instalador se cerró. Registro: $Log"; break }
        }
    }
    $d = Read-Avance
    Write-Host ($d.final.texto)
    exit ([int](-not $d.final.ok))
}

# ---------------------------------------------------------------- WPF
[xml]$xaml = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Luna" WindowStyle="None" ResizeMode="NoResize" WindowState="Maximized" Background="Black"
        ShowInTaskbar="True" Cursor="None" Topmost="True">
  <Grid>
    <Image x:Name="Fondo" Stretch="UniformToFill">
      <Image.Effect><BlurEffect Radius="40" KernelType="Gaussian"/></Image.Effect>
    </Image>
    <Rectangle Fill="#000000" Opacity="0.45"/>
    <StackPanel x:Name="Centro" VerticalAlignment="Center" HorizontalAlignment="Center" Margin="0,0,0,40">
      <Grid Width="300" Height="300" HorizontalAlignment="Center">
        <Ellipse x:Name="Halo" Width="300" Height="300" IsHitTestVisible="False">
          <Ellipse.Fill>
            <RadialGradientBrush>
              <GradientStop Color="#C0DCE8FF" Offset="0"/>
              <GradientStop Color="#5582A8F0" Offset="0.40"/>
              <GradientStop Color="#00000000" Offset="1"/>
            </RadialGradientBrush>
          </Ellipse.Fill>
        </Ellipse>
        <Viewport3D Width="230" Height="230" IsHitTestVisible="False">
          <Viewport3D.Camera>
            <PerspectiveCamera Position="0,0,5.2" LookDirection="0,0,-1" UpDirection="0,1,0" FieldOfView="40"/>
          </Viewport3D.Camera>
          <ModelVisual3D x:Name="CuboModelo"/>
        </Viewport3D>
      </Grid>
      <TextBlock x:Name="Pct" Text="0%" Foreground="White" FontFamily="Segoe UI Variable Display, Segoe UI" FontSize="32" HorizontalAlignment="Center" Margin="0,10,0,0"/>
      <TextBlock x:Name="Eta" Text="Calculando el tiempo…" Foreground="#E8E8E8" FontFamily="Segoe UI Variable Display, Segoe UI" FontSize="20" HorizontalAlignment="Center" Margin="0,8,0,0"/>
      <TextBlock x:Name="Paso" Text="Preparando…" Foreground="#B9B9B9" FontFamily="Segoe UI Variable Display, Segoe UI" FontSize="16" HorizontalAlignment="Center" Margin="0,8,0,0" TextAlignment="Center" TextWrapping="Wrap" MaxWidth="900"/>
      <TextBlock x:Name="Detalle" Text="" Foreground="#9A9A9A" FontFamily="Segoe UI Variable Display, Segoe UI" FontSize="14" HorizontalAlignment="Center" Margin="0,6,0,0"/>
    </StackPanel>
    <TextBlock x:Name="Aviso" Text="Luna está preparando tu equipo · Esc minimiza esta pantalla" Foreground="#9A9A9A" FontFamily="Segoe UI Variable Display, Segoe UI" FontSize="14"
               HorizontalAlignment="Center" VerticalAlignment="Bottom" Margin="40,0,40,50" TextAlignment="Center" TextWrapping="Wrap"/>
    <Border x:Name="Panel" Visibility="Collapsed" Background="#F21B1C1B" CornerRadius="16" Padding="26,22,26,20"
            HorizontalAlignment="Center" VerticalAlignment="Center" MaxWidth="980" Cursor="Arrow">
      <DockPanel x:Name="PanelDock" LastChildFill="True">
        <StackPanel DockPanel.Dock="Top">
          <TextBlock x:Name="PTitulo" Foreground="White" FontFamily="Segoe UI Variable Display, Segoe UI" FontSize="22" TextWrapping="Wrap"/>
          <TextBlock x:Name="PTexto" Foreground="#A8A8A8" FontFamily="Segoe UI Variable Display, Segoe UI" FontSize="14" TextWrapping="Wrap" Margin="0,6,0,10"/>
        </StackPanel>
        <DockPanel x:Name="PBotones" DockPanel.Dock="Bottom" Margin="0,14,0,0" LastChildFill="False"/>
        <ScrollViewer x:Name="PScroll" VerticalScrollBarVisibility="Auto">
          <StackPanel x:Name="PLista"/>
        </ScrollViewer>
      </DockPanel>
    </Border>
  </Grid>
</Window>
'@
$ventana = [Windows.Markup.XamlReader]::Load((New-Object System.Xml.XmlNodeReader $xaml))
$ui = @{}
foreach ($n in 'Fondo', 'Halo', 'CuboModelo', 'Pct', 'Eta', 'Paso', 'Detalle', 'Aviso', 'Panel', 'PTitulo', 'PTexto', 'PBotones', 'PScroll', 'PLista', 'Centro') {
    $ui[$n] = $ventana.FindName($n)
}

# Fondo: la pantalla de ahora, desenfocada y oscura.
try {
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bmp = New-Object System.Drawing.Bitmap ([int]($b.Width)), ([int]($b.Height))
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $g.Dispose()
    $chica = New-Object System.Drawing.Bitmap ([Math]::Max(1, [int]($b.Width / 16))), ([Math]::Max(1, [int]($b.Height / 16)))
    $g = [System.Drawing.Graphics]::FromImage($chica)
    $g.InterpolationMode = 'HighQualityBilinear'
    $g.DrawImage($bmp, 0, 0, $chica.Width, $chica.Height)
    $g.Dispose(); $bmp.Dispose()
    $ms = New-Object IO.MemoryStream
    $chica.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    $chica.Dispose()
    $img = New-Object Windows.Media.Imaging.BitmapImage
    $img.BeginInit(); $img.StreamSource = $ms; $img.CacheOption = 'OnLoad'; $img.EndInit()
    $ui.Fondo.Source = $img
} catch { }

# La luna (2026-12-20, usuario): "debe ser la luna de minecraft pero debe estar girando lentamente y al llegar a luna
# llena debe representar el 100%"; "debe cargar cruzando el cubo", "inicia de la esquina superior izquierda" y termina
# en la "inferior derecha", "cada cubo es un porcentaje". Un cubo 3D de 10x10 cuadritos por cara que gira despacio; los
# cuadritos se encienden cruzando el cubo en diagonal, de su esquina de arriba a la izquierda (al frente) a la de abajo
# a la derecha (atrás). Va pintado en el cubo, así gira con él. Se dibuja aquí mismo: sale desde el primer segundo.
$script:caraLuna = @(  # 10x10, dibujo propio de Luna
    'wwlwwwwgww', 'wggwwlwwww', 'wggwwwwllw', 'wwwwlwwllw', 'lwwwwwwwww',
    'wwwggwwwgw', 'wlwggwlwww', 'wwwwwwwwlw', 'wgwwllwwww', 'wwwwllwwgw')
$script:tonos = @{ w = @(255, 246, 240); l = @(236, 214, 204); g = @(206, 172, 160) }  # BGR: blanco azulado, grises
$script:carasCubo = @(  # 4 esquinas por cara (en orden), mirando hacia afuera; uv: (0,1) (1,1) (1,0) (0,0)
    @(@(-1,-1, 1), @( 1,-1, 1), @( 1, 1, 1), @(-1, 1, 1)), @(@( 1,-1,-1), @(-1,-1,-1), @(-1, 1,-1), @( 1, 1,-1)),
    @(@( 1,-1, 1), @( 1,-1,-1), @( 1, 1,-1), @( 1, 1, 1)), @(@(-1,-1,-1), @(-1,-1, 1), @(-1, 1, 1), @(-1, 1,-1)),
    @(@(-1, 1, 1), @( 1, 1, 1), @( 1, 1,-1), @(-1, 1,-1)), @(@(-1,-1,-1), @( 1,-1,-1), @( 1,-1, 1), @(-1,-1, 1)))
# Turno de cada cuadrito (1..600): por su distancia a la esquina de inicio (-1, 1, 1), medida sobre la diagonal.
$todos = New-Object Collections.Generic.List[object]
for ($k = 0; $k -lt 6; $k++) {
    $c = $script:carasCubo[$k]
    for ($y = 0; $y -lt 10; $y++) { for ($x = 0; $x -lt 10; $x++) {
        $u = ($x + 0.5) / 10; $v = ($y + 0.5) / 10
        $p = @(0..2 | ForEach-Object { $c[3][$_] + $u * ($c[2][$_] - $c[3][$_]) + $v * ($c[0][$_] - $c[3][$_]) })
        $todos.Add([pscustomobject]@{ k = $k; i = $y * 10 + $x; d = [Math]::Round($p[0] - $p[1] - $p[2], 4); y = $p[1] }) } }
}
$script:turno = @(0..5 | ForEach-Object { , (New-Object int[] 100) })
$n = 0
foreach ($q in ($todos | Sort-Object d, @{ Expression = 'y'; Descending = $true }, k, i)) { $n++; $script:turno[$q.k][$q.i] = $n }
$script:totalCuadritos = $n
function New-Cara([int]$Cara, [int]$Encendidos) {
    $esc = 12; $lado = 10 * $esc
    $px = New-Object byte[] ($lado * $lado * 4)
    $fila = New-Object byte[] ($lado * 4)
    for ($y = 0; $y -lt 10; $y++) {
        for ($x = 0; $x -lt 10; $x++) {
            $col = @(30, 18, 12)  # apagado: azul noche, sin color
            if ($script:turno[$Cara][$y * 10 + $x] -le $Encendidos) { $col = $script:tonos[[string]$script:caraLuna[$y][$x]] }
            for ($xx = 0; $xx -lt $esc; $xx++) {
                $i = ($x * $esc + $xx) * 4; $fila[$i] = $col[0]; $fila[$i + 1] = $col[1]; $fila[$i + 2] = $col[2]; $fila[$i + 3] = 255 }
        }
        for ($yy = 0; $yy -lt $esc; $yy++) { [Array]::Copy($fila, 0, $px, ($y * $esc + $yy) * $lado * 4, $lado * 4) }
    }
    $wb = New-Object Windows.Media.Imaging.WriteableBitmap $lado, $lado, 96, 96, ([Windows.Media.PixelFormats]::Bgra32), $null
    $wb.WritePixels((New-Object Windows.Int32Rect 0, 0, $lado, $lado), $px, $lado * 4, 0)
    $wb.Freeze()
    $pincel = New-Object Windows.Media.ImageBrush $wb
    [Windows.Media.RenderOptions]::SetBitmapScalingMode($pincel, 'NearestNeighbor')
    return New-Object Windows.Media.Media3D.DiffuseMaterial $pincel
}
function New-CaraMalla([int]$Cara) {
    $m = New-Object Windows.Media.Media3D.MeshGeometry3D
    $c = $script:carasCubo[$Cara]
    $uv = @(@(0, 1), @(1, 1), @(1, 0), @(0, 0))
    for ($k = 0; $k -lt 4; $k++) {
        $m.Positions.Add((New-Object Windows.Media.Media3D.Point3D $c[$k][0], $c[$k][1], $c[$k][2]))
        $m.TextureCoordinates.Add((New-Object Windows.Point $uv[$k][0], $uv[$k][1]))
    }
    foreach ($i in 0, 1, 2, 0, 2, 3) { $m.TriangleIndices.Add($i) }
    return $m
}
$giro = New-Object Windows.Media.Media3D.AxisAngleRotation3D (New-Object Windows.Media.Media3D.Vector3D 0, 1, 0), 0
$transformacion = New-Object Windows.Media.Media3D.Transform3DGroup
$transformacion.Children.Add((New-Object Windows.Media.Media3D.RotateTransform3D $giro))
$transformacion.Children.Add((New-Object Windows.Media.Media3D.RotateTransform3D (New-Object Windows.Media.Media3D.AxisAngleRotation3D (New-Object Windows.Media.Media3D.Vector3D 1, 0, 0), 24)))
$transformacion.Children.Add((New-Object Windows.Media.Media3D.RotateTransform3D (New-Object Windows.Media.Media3D.AxisAngleRotation3D (New-Object Windows.Media.Media3D.Vector3D 0, 0, 1), 14)))
$escena = New-Object Windows.Media.Media3D.Model3DGroup
$escena.Children.Add((New-Object Windows.Media.Media3D.AmbientLight ([Windows.Media.Color]::FromRgb(120, 122, 138))))
$escena.Children.Add((New-Object Windows.Media.Media3D.DirectionalLight ([Windows.Media.Color]::FromRgb(170, 172, 185)), (New-Object Windows.Media.Media3D.Vector3D -0.5, -0.4, -1)))
$script:carasModelo = @(0..5 | ForEach-Object {
    $g = New-Object Windows.Media.Media3D.GeometryModel3D (New-CaraMalla $_), (New-Cara $_ 0)
    $g.Transform = $transformacion
    $escena.Children.Add($g)
    $g })
$ui.CuboModelo.Content = $escena
$vuelta = New-Object Windows.Media.Animation.DoubleAnimation 0, 360, (New-Object Windows.Duration ([TimeSpan]::FromSeconds(40)))
$vuelta.RepeatBehavior = [Windows.Media.Animation.RepeatBehavior]::Forever
$giro.BeginAnimation([Windows.Media.Media3D.AxisAngleRotation3D]::AngleProperty, $vuelta)
$script:pctLuna = -1
$script:materiales = @{}
function Set-FaseLuna([int]$Pct) {  # 0..100 %; 100 % = todo el cubo encendido (luna llena)
    $Pct = [Math]::Max(0, [Math]::Min(100, $Pct))
    if ($Pct -eq $script:pctLuna) { return }
    $script:pctLuna = $Pct
    $encendidos = [int][Math]::Round($script:totalCuadritos * $Pct / 100)
    for ($k = 0; $k -lt 6; $k++) {
        $clave = "$k-$encendidos"
        if (-not $script:materiales.ContainsKey($clave)) { $script:materiales[$clave] = New-Cara $k $encendidos }
        $script:carasModelo[$k].Material = $script:materiales[$clave]
    }
    $ui.Halo.Opacity = 0.12 + 0.88 * $Pct / 100  # más luz conforme se llena
}
Set-FaseLuna 0

function Get-TextoEta($s) {
    if ($null -eq $s) { return 'Calculando el tiempo…' }
    if ($s -lt 60) { return 'Falta menos de un minuto' }
    $m = [int][Math]::Round($s / 60)
    if ($m -lt 60) { return "Faltan unos $m min" }
    return ('Faltan unas {0} h {1:00} min' -f [Math]::Floor($m / 60), ($m % 60))
}

$fuente = New-Object Windows.Media.FontFamily 'Segoe UI Variable Display, Segoe UI'
function New-Texto([string]$t, [double]$tam = 14, [string]$color = '#E8E8E8', [switch]$Negrita) {
    $tb = New-Object Windows.Controls.TextBlock
    $tb.Text = $t; $tb.FontSize = $tam; $tb.FontFamily = $fuente; $tb.TextWrapping = 'Wrap'
    $tb.Foreground = (New-Object Windows.Media.BrushConverter).ConvertFromString($color)
    if ($Negrita) { $tb.FontWeight = 'SemiBold' }
    return $tb
}
function New-Boton([string]$t, [switch]$Principal) {
    $b = New-Object Windows.Controls.Button
    $b.Content = $t; $b.FontSize = 15; $b.FontFamily = $fuente; $b.Padding = '18,8,18,8'; $b.Margin = '8,0,0,0'
    $b.BorderThickness = 0; $b.Cursor = 'Hand'
    $conv = New-Object Windows.Media.BrushConverter
    $b.Background = $conv.ConvertFromString($(if ($Principal) { '#E8E8E8' } else { '#2D2F2D' }))
    $b.Foreground = $conv.ConvertFromString($(if ($Principal) { '#111111' } else { '#FFFFFF' }))
    return $b
}

$script:preguntaId = $null
$script:casillas = @{}
$script:campos = @{}   # 2026-12-21: campos de texto (p. ej. el enlace del canal del creador de contenido)
$script:botonesMarca = @()

function Update-BotonesMarca {
    $alguna = $false
    foreach ($lista in $script:casillas.Values) { foreach ($c in $lista) { if ($c.IsChecked) { $alguna = $true } } }
    foreach ($b in $script:botonesMarca) { $b.IsEnabled = $alguna }
}

function Send-Respuesta([string]$Boton) {
    $elegidos = @{}
    foreach ($k in $script:casillas.Keys) {
        $sel = New-Object Collections.Generic.List[int]
        $i = 0
        foreach ($c in $script:casillas[$k]) { if ($c.IsChecked) { $sel.Add($i) }; $i++ }
        $elegidos[$k] = $sel.ToArray()
    }
    $textos = @{}
    foreach ($k in $script:campos.Keys) { $textos[$k] = $script:campos[$k].Text }
    $r = @{ id = $script:preguntaId; boton = $Boton; elegidos = $elegidos; textos = $textos }
    [IO.File]::WriteAllText($Respuesta, ($r | ConvertTo-Json -Depth 5 -Compress), $utf8)
    $ui.Panel.Visibility = 'Collapsed'; $ui.Centro.Visibility = 'Visible'
    $ventana.Cursor = [Windows.Input.Cursors]::None
}

function Show-Pregunta($p) {
    $script:preguntaId = $p.id
    $script:casillas = @{}; $script:campos = @{}; $script:botonesMarca = @()
    $ui.PTitulo.Text = $p.titulo; $ui.PTexto.Text = $p.texto
    $ui.PLista.Children.Clear(); $ui.PBotones.Children.Clear()
    foreach ($g in @($p.grupos)) {
        if (-not $g) { continue }
        $cab = New-Object Windows.Controls.DockPanel
        $cab.Margin = '0,12,0,4'
        $tit = New-Texto $g.titulo 16 '#FFFFFF' -Negrita
        if ($g.marcar_todos) {
            $mt = New-Boton 'Marcar todos'
            $mt.FontSize = 12; $mt.Padding = '10,3,10,3'
            [Windows.Controls.DockPanel]::SetDock($mt, 'Right')
            $mt.Tag = $g.clave
            $mt.Add_Click({ param($s, $e) foreach ($c in $script:casillas[$s.Tag]) { $c.IsChecked = $true } })
            [void]$cab.Children.Add($mt)
        }
        [void]$cab.Children.Add($tit)
        [void]$ui.PLista.Children.Add($cab)
        $lista = New-Object Collections.ArrayList
        foreach ($it in @($g.items)) {
            $cb = New-Object Windows.Controls.CheckBox
            $cb.Content = (New-Texto $it.texto 13 '#E8E8E8')
            $cb.IsChecked = [bool]$it.marcado
            $cb.Margin = '4,3,0,3'; $cb.Foreground = 'White'; $cb.VerticalContentAlignment = 'Top'
            $cb.Add_Checked({ Update-BotonesMarca }); $cb.Add_Unchecked({ Update-BotonesMarca })
            [void]$lista.Add($cb)
            [void]$ui.PLista.Children.Add($cb)
        }
        $script:casillas[$g.clave] = $lista
        foreach ($cp in @($g.campos)) {
            if (-not $cp) { continue }
            $conv = New-Object Windows.Media.BrushConverter
            [void]$ui.PLista.Children.Add((New-Texto $cp.texto 12 '#A8A8A8'))
            $tx = New-Object Windows.Controls.TextBox
            $tx.Text = "$($cp.valor)"; $tx.FontSize = 14; $tx.FontFamily = $fuente; $tx.Padding = '8,5,8,5'
            $tx.Margin = '4,3,0,6'; $tx.Background = $conv.ConvertFromString('#2D2F2D')
            $tx.Foreground = $conv.ConvertFromString('#FFFFFF'); $tx.CaretBrush = $tx.Foreground
            $tx.BorderBrush = $conv.ConvertFromString('#5A5C5A')
            [void]$ui.PLista.Children.Add($tx)
            $script:campos[$cp.clave] = $tx
        }
    }
    # Botones: abajo SIEMPRE visibles (2026-12-20: con muchas filas quedaban fuera de la ventana).
    foreach ($bt in @($p.botones)) {
        $b = New-Boton $bt.texto -Principal:([bool]$bt.principal)
        [Windows.Controls.DockPanel]::SetDock($b, 'Right')
        $b.Tag = $bt.id
        $b.Add_Click({ param($s, $e) Send-Respuesta $s.Tag })
        if ($bt.requiere_marca) { $script:botonesMarca += $b }
        [void]$ui.PBotones.Children.Add($b)
    }
    $ui.PScroll.MaxHeight = [Math]::Max(200, $ventana.ActualHeight * 0.62)
    Update-BotonesMarca
    $ui.Centro.Visibility = 'Collapsed'; $ui.Panel.Visibility = 'Visible'
    $ventana.Cursor = [Windows.Input.Cursors]::Arrow
    # Que no se quede escondida detrás de otra ventana mientras espera tu respuesta.
    if ($ventana.WindowState -eq 'Minimized') { $ventana.WindowState = 'Maximized' }
    $ventana.Topmost = $true; [void]$ventana.Activate()
}

$script:final = $null
function Show-Final($f) {
    $script:final = $f
    $ventana.Topmost = $false  # ya terminó: el registro y lo demás pueden quedar encima
    $script:preguntaId = 'final'
    $ui.PLista.Children.Clear(); $ui.PBotones.Children.Clear()
    $fallos = @($f.fallos | Where-Object { $_ })
    $gracias = $f.ok -and -not $fallos.Count
    if ($gracias) {
        # 2026-12-20, usuario: "al terminar la configuración y descarga de todo la ventana debe de decir un
        # agradecimiento por la instalación y que todo está listo".
        $ui.PTitulo.Text = if ($f.titulo) { "$($f.titulo)" } else { '¡Gracias por instalar Luna!' }
        $ui.PTexto.Text = if ($f.mensaje) { "$($f.mensaje)" } else { 'Todo está listo: se descargó y configuró todo en tu equipo.' }
    } else {
        $ui.PTitulo.Text = if ($f.ok) { "Luna quedó lista, con $($fallos.Count) cosa(s) por revisar" } else { 'Luna no terminó de instalarse' }
        $ui.PTexto.Text = 'Esto no salió bien. Puedes volver a correr el instalador: lo que ya está no se repite.'
        foreach ($x in $fallos) { [void]$ui.PLista.Children.Add((New-Texto "• $x" 14 '#FFB4A8')) }
    }
    if ($f.texto -and -not $gracias) {  # con todo bien no hace falta el detalle técnico
        $det = New-Texto $f.texto 12 '#A8A8A8'
        $det.Margin = '0,12,0,0'
        [void]$ui.PLista.Children.Add($det)
    }
    $cerrar = New-Boton 'Cerrar' -Principal
    [Windows.Controls.DockPanel]::SetDock($cerrar, 'Right')
    $cerrar.Add_Click({ $ventana.Close() })
    [void]$ui.PBotones.Children.Add($cerrar)
    if (Test-Path -LiteralPath $Log) {
        $verLog = New-Boton 'Ver el registro'
        [Windows.Controls.DockPanel]::SetDock($verLog, 'Right')
        $verLog.Add_Click({ Start-Process notepad.exe -ArgumentList "`"$Log`"" })
        [void]$ui.PBotones.Children.Add($verLog)
    }
    $ui.PScroll.MaxHeight = [Math]::Max(200, $ventana.ActualHeight * 0.62)
    if ($gracias) {  # la luna llena sigue girando arriba del agradecimiento
        Set-FaseLuna 100
        foreach ($n in 'Pct', 'Eta', 'Paso', 'Detalle') { $ui[$n].Visibility = 'Collapsed' }
        $ui.Centro.VerticalAlignment = 'Top'; $ui.Centro.Margin = '0,60,0,0'
        $ui.Panel.VerticalAlignment = 'Top'; $ui.Panel.Margin = '0,380,0,0'
        $ui.PTitulo.FontSize = 30; $ui.PTitulo.HorizontalAlignment = 'Center'; $ui.PTexto.HorizontalAlignment = 'Center'
        $ui.PTexto.FontSize = 16; $ui.PTexto.TextAlignment = 'Center'
        $ui.Aviso.Text = ''
    } else {
        $ui.Centro.Visibility = 'Collapsed'
    }
    $ui.Panel.Visibility = 'Visible'
    $ventana.Cursor = [Windows.Input.Cursors]::Arrow
    if ($ventana.WindowState -eq 'Minimized') { $ventana.WindowState = 'Maximized' }
    [void]$ventana.Activate()
}

$ventana.Add_KeyDown({ param($s, $e) if ($e.Key -eq 'Escape') { $ventana.WindowState = 'Minimized' } })

$script:atras = 0
$temporizador = New-Object Windows.Threading.DispatcherTimer
$temporizador.Interval = [TimeSpan]::FromMilliseconds(300)
$temporizador.Add_Tick({
    try { [IO.File]::WriteAllText($Vivo, (Get-Date).ToString('o'), $utf8) } catch { }  # latido: la pantalla sigue abierta
    if ($script:final) { return }
    # 2026-12-22 (N7): se queda al frente mientras instala, aunque otro programa abra su ventana. Esc la minimiza y así se respeta.
    if (-not $ventana.IsActive -and $ventana.WindowState -ne 'Minimized') {
        $script:atras++
        if ($script:atras -ge 7) { $script:atras = 0; $ventana.Topmost = $false; $ventana.Topmost = $true }
    } else { $script:atras = 0 }
    $d = Read-Avance
    if ($d) {
        $pct = [double]$d.pct
        # Descargar y preparar Python van del 0 al 10 %; el primer arranque de Luna, del 10 al 100 %.
        $mostrado = if ($d.fase -eq 'luna') { 10 + 0.9 * $pct } else { [Math]::Min(10, $pct * 10 / 14) }
        if ($d.fin) { $mostrado = 100 }
        $ui.Pct.Text = ('{0:N0}%' -f [Math]::Floor($mostrado))
        Set-FaseLuna ([int]$mostrado)
        $ui.Eta.Text = if ($d.fin) { 'Listo' } else { Get-TextoEta $d.eta_s }
        $ui.Paso.Text = if ($d.paso) { $d.paso } else { 'Preparando…' }
        $ui.Detalle.Text = "$($d.detalle)"
        if ($d.aviso) { $ui.Aviso.Text = $d.aviso }
        if ($d.pregunta -and $d.pregunta.id -ne $script:preguntaId) { Show-Pregunta $d.pregunta }
        if ($d.fin) { Show-Final $d.final; return }
    }
    # Con -SoloPantalla no hay proceso propio: se vigila el de Luna. Si murió sin avisar, se dice en vez de esperar siempre.
    if ($script:Vigilar -and -not (Get-Process -Id $script:Vigilar -ErrorAction SilentlyContinue)) {
        Start-Sleep -Milliseconds 800
        $d = Read-Avance
        if (-not $d -or -not $d.fin) { Stop-ConError 'Luna se cerró sin terminar. Abre una consola y escribe: luna salud' }
        $script:Vigilar = 0
    }
    if ($script:proceso -and $script:proceso.HasExited) {
        if ($script:fase -eq 'descargar' -and $script:proceso.ExitCode -eq 0) {
            $script:fase = 'trabajar'
            Start-Siguiente
        } else {
            Start-Sleep -Milliseconds 800
            $d = Read-Avance
            if (-not $d -or -not $d.fin) { Stop-ConError "El instalador se cerró sin terminar. Registro: $Log" }
            $script:proceso = $null
        }
    }
})

# La pantalla no se apaga ni se suspende la PC mientras esta ventana esté abierta (usuario 2026-12-20).
# ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED en el hilo de la ventana; se suelta al cerrarla.
try {
    Add-Type -Namespace Luna -Name Energia -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
    [void][Luna.Energia]::SetThreadExecutionState([uint32]'0x80000003')
} catch { }
$ventana.Add_ContentRendered({ if (-not $SoloPantalla) { Start-Siguiente } })
$ventana.Add_Closed({ $temporizador.Stop(); Remove-Item -LiteralPath $Vivo -Force -ErrorAction SilentlyContinue })
$temporizador.Start()
[void]$ventana.ShowDialog()

$d = Read-Avance
if ($d -and $d.fin) {
    if ($d.final.ok) { Write-Host "`nListo. Abre una consola nueva y escribe: luna" -ForegroundColor Green }
    else { Write-Host "`nLuna no terminó de instalarse: $(@($d.final.fallos) -join '; ')`nRegistro: $Log" -ForegroundColor Yellow }
} elseif (-not $SoloPantalla) {
    Write-Host "`nCerraste la pantalla; Luna sigue instalándose en segundo plano. Registro: $Log" -ForegroundColor Yellow
}
