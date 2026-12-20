# Muestra una notificación de Windows con un recordatorio de MiSistema.
# Lo llama la tarea del Programador de tareas a la hora que pediste; la IA no participa.
# El texto llega en Base64 para que comillas o acentos no rompan el comando.
param([Parameter(Mandatory = $true)][string]$Texto64, [string]$Titulo = 'Recordatorio')

$ErrorActionPreference = 'Stop'

$texto = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($Texto64))
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]

$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
# Los avisos de partida permiten decidir cuándo cerrar el juego o cambiar de perfil.
$persistente = $Titulo -in @('Recordatorio', 'Prueba terminada', 'Prueba de perfiles', 'Resultado de la prueba de Roblox', 'Norbanner de Luna: arreglos disponibles', 'Norbanner de Luna: versión nueva', 'Norbanner: lo nuevo del diseño que se puede mejorar','Norbanner: no se pudieron tomar los arreglos')
if ($persistente) {
  $xml.LoadXml('<toast scenario="reminder"><visual><binding template="ToastGeneric"><text/><text/></binding></visual><actions><action content="Listo" arguments="dismiss" activationType="system"/></actions></toast>')
} else {
  $xml.LoadXml('<toast><visual><binding template="ToastGeneric"><text/><text/></binding></visual></toast>')
}
$xml.GetElementsByTagName('text').Item(0).AppendChild($xml.CreateTextNode($Titulo)) | Out-Null
$xml.GetElementsByTagName('text').Item(1).AppendChild($xml.CreateTextNode($texto)) | Out-Null  # nodo de texto: nada se interpreta como XML

# AppId de PowerShell: Windows lo reconoce sin registrar una app propia.
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
$notificador = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app)
if ($notificador.Setting -ne 'Enabled') {
  throw "Windows bloquea las notificaciones de MiSistema: $($notificador.Setting)"
}
$notificador.Show([Windows.UI.Notifications.ToastNotification]::new($xml))
if ($Titulo -eq 'Prueba terminada') {
  [System.Media.SystemSounds]::Exclamation.Play()
  Start-Sleep -Milliseconds 700
}
