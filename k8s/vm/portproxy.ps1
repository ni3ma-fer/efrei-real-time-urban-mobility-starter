#Requires -RunAsAdministrator
<#
  Redirige 127.0.0.1:2222 (hôte Windows) vers le port SSH de la VM K3s.

  Pourquoi : Jenkins tourne dans Docker Desktop (réseau WSL) et la VM Multipass dans le
  « Default Switch » Hyper-V ; Windows ne route pas entre ces deux réseaux. Jenkins se
  connecte donc à host.docker.internal:2222, que Docker Desktop renvoie vers 127.0.0.1
  de l'hôte, puis cette règle vers la VM.

  À relancer (PowerShell en administrateur) après un redémarrage du PC si l'IP de la VM
  a changé :
      powershell -ExecutionPolicy Bypass -File k8s\vm\portproxy.ps1
#>
param(
    [string]$VmName = 'urban-mobility-k3s',
    [int]$ListenPort = 2222
)

$match = multipass info $VmName | Select-String 'IPv4:\s+(\S+)'
if (-not $match) { throw "VM $VmName introuvable ou arrêtée (multipass start $VmName)" }
$ip = $match.Matches[0].Groups[1].Value

netsh interface portproxy delete v4tov4 listenaddress=127.0.0.1 listenport=$ListenPort 2>$null | Out-Null
netsh interface portproxy add v4tov4 listenaddress=127.0.0.1 listenport=$ListenPort connectaddress=$ip connectport=22
Write-Host "127.0.0.1:$ListenPort -> ${ip}:22"
netsh interface portproxy show v4tov4
