# Writes a .env with new secrets for one of the Compose setups:  pwsh deploy/setup.ps1 solo|standard
param([Parameter(Mandatory)][ValidateSet('solo', 'standard')][string]$Setup)
$ErrorActionPreference = 'Stop'

function New-Secret([int]$Bytes) {
    $data = [byte[]]::new($Bytes)
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    $generator.GetBytes($data)
    $generator.Dispose()
    -join ($data | ForEach-Object { $_.ToString('x2') })
}

$file = Join-Path $PSScriptRoot "$Setup/.env"
if (Test-Path $file) {
    Write-Error "$file already exists; nothing was changed."
}

$lines = @("JWT_SECRET=$(New-Secret 32)", "ADMIN_PASSWORD=$(New-Secret 9)")
if ($Setup -eq 'standard') {
    $lines += "INTERNAL_SECRET=$(New-Secret 32)"
    $lines += "POSTGRES_PASSWORD=$(New-Secret 24)"
    $lines += '# Your domain name, for HTTPS. Leave it out on a home network.'
    $lines += '# KAIRO_ADDRESS=chat.example.org'
    $lines += "# A folder for people's files, such as a mounted NAS, instead of a Docker volume."
    $lines += '# FILES_DIR=/mnt/nas/kairo'
}
# Without a byte order mark, which Docker Compose would take for part of the first name.
[IO.File]::WriteAllLines($file, $lines, [Text.UTF8Encoding]::new($false))

Write-Host "Wrote $file. Sign in as 'admin' with the ADMIN_PASSWORD in it."
