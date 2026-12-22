@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "certs\QuantStudio-CodeSign.cer" (
  echo 找不到证书文件 certs\QuantStudio-CodeSign.cer
  pause
  exit /b 1
)
certutil -user -addstore -f Root "certs\QuantStudio-CodeSign.cer"
certutil -user -addstore -f TrustedPublisher "certs\QuantStudio-CodeSign.cer"
pause
