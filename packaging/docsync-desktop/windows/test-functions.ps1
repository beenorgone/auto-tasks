# Parse the production script and load function definitions only, never its installer entry point.
$ErrorActionPreference = 'Stop'
$tokens = $null
$errors = $null
$path = Join-Path $PSScriptRoot 'DocSync.ps1'
$ast = [System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw ($errors -join [Environment]::NewLine) }
$definitions = $ast.FindAll({ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true)
foreach ($definition in $definitions) { . ([ScriptBlock]::Create($definition.Extent.Text)) }
$actual = To-LinuxPath 'C:\Users\Warehouse Operator\Downloads'
if ($actual -ne '/mnt/c/Users/Warehouse Operator/Downloads') { throw 'Drive path conversion failed.' }
$actual = To-LinuxPath 'D:\Kho Việt\Tải về'
if ($actual -ne '/mnt/d/Kho Việt/Tải về') { throw 'Unicode drive path conversion failed.' }
$rejected = $false
try { $null = To-LinuxPath '\\server\downloads' } catch { $rejected = $true }
if (-not $rejected) { throw 'UNC path was not rejected.' }
$temporary = Join-Path ([IO.Path]::GetTempPath()) ('docsync-pstest-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $temporary
try {
    $script:StateFile = Join-Path $temporary 'installation.json'
    $original = [pscustomobject]@{ installationId = 'a' * 32; created = $true; configured = $false }
    Write-State $original
    $saved = Read-State
    if ($saved.installationId -ne $original.installationId -or $saved.configured) { throw 'Installation state round-trip failed.' }
} finally { Remove-Item -LiteralPath $temporary -Recurse -Force }
'PowerShell parsing and 4 function checks passed. No Windows installation was run.'
