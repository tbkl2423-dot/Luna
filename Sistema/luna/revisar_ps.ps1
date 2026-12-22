# Analiza (sin ejecutar) un script escrito por la IA y devuelve en JSON todo lo que hace. Lo decide taller.py.
param([Parameter(Mandatory)][string]$Archivo)
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$codigo = [IO.File]::ReadAllText($Archivo, [Text.Encoding]::UTF8)
$tokens = $null; $errores = $null
$ast = [Management.Automation.Language.Parser]::ParseInput($codigo, [ref]$tokens, [ref]$errores)
$L = 'System.Management.Automation.Language.'
function Find-Nodo($tipo) { $t = ($L + $tipo) -as [type]; ,@($ast.FindAll({ param($n) $n -is $t }.GetNewClosure(), $true)) }

$comandos = foreach ($c in (Find-Nodo 'CommandAst')) {
    $nombre = $c.GetCommandName()
    if ($nombre) { $a = Get-Alias -Name ([Management.Automation.WildcardPattern]::Escape($nombre)) -ErrorAction SilentlyContinue
        if ($a) { $nombre = $a.Definition } }
    $elementos = foreach ($e in ($c.CommandElements | Select-Object -Skip 1)) {
        $valor = $null
        if ($e -is [Management.Automation.Language.CommandParameterAst]) {
            $arg = $null
            if ($e.Argument) { $arg = $e.Argument.Extent.Text }
            [pscustomobject]@{ tipo = 'parametro'; valor = $e.ParameterName; arg = $arg }
        } else {
            $tipo = $e.GetType().Name
            if ($e -is [Management.Automation.Language.ConstantExpressionAst]) { $valor = [string]$e.Value; $tipo = 'constante' }
            [pscustomobject]@{ tipo = $tipo; valor = $valor; arg = $null; texto = $e.Extent.Text }
        }
    }
    [pscustomobject]@{ nombre = $nombre; punto = ([string]$c.InvocationOperator -eq 'Dot'); elementos = @($elementos) }
}
$metodos = foreach ($m in (Find-Nodo 'InvokeMemberExpressionAst')) {
    $n = $null
    if ($m.Member -is [Management.Automation.Language.StringConstantExpressionAst]) { $n = $m.Member.Value }
    $n
}
$asigna = foreach ($a in (Find-Nodo 'AssignmentStatementAst')) {
    if ($a.Left.FindAll({ param($n) $n -is [Management.Automation.Language.MemberExpressionAst] }, $true)) { $a.Left.Extent.Text }
}
$unarios = foreach ($u in (Find-Nodo 'UnaryExpressionAst')) {
    if ("$($u.TokenKind)" -match 'PlusPlus|MinusMinus' -and $u.Child -is [Management.Automation.Language.MemberExpressionAst]) { $u.Extent.Text }
}
$tipos = @((Find-Nodo 'TypeExpressionAst') | ForEach-Object { $_.TypeName.FullName }) +
         @((Find-Nodo 'TypeConstraintAst') | ForEach-Object { $_.TypeName.FullName }) +
         @((Find-Nodo 'AttributeAst') | ForEach-Object { 'atributo:' + $_.TypeName.FullName })
$prohibido = @()
foreach ($t in 'FileRedirectionAst', 'UsingStatementAst', 'TypeDefinitionAst', 'ConfigurationDefinitionAst', 'FunctionDefinitionAst', 'TrapStatementAst') {
    if ((Find-Nodo $t).Count) { $prohibido += $t }
}
if (@((Find-Nodo 'VariableExpressionAst') | Where-Object Splatted).Count) { $prohibido += 'splatting @variable' }
[pscustomobject]@{
    errores = @($errores | ForEach-Object { "línea $($_.Extent.StartLineNumber): $($_.Message)" })
    comandos = @($comandos); metodos = @($metodos); asigna = @(@($asigna) + @($unarios) | Where-Object { $_ })
    tipos = @($tipos | Select-Object -Unique); prohibido = @($prohibido)
    variables = @((Find-Nodo 'VariableExpressionAst') | ForEach-Object { $_.VariablePath.UserPath } | Select-Object -Unique)
    textos = @(@(Find-Nodo 'StringConstantExpressionAst') + @(Find-Nodo 'ExpandableStringExpressionAst') | ForEach-Object { $_.Value } | Select-Object -Unique)
} | ConvertTo-Json -Depth 6 -Compress
