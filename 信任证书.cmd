@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "certs\thesisfolio-CodeSign.cer" (
  echo 找不到证书文件 certs\thesisfolio-CodeSign.cer
  pause
  exit /b 1
)
certutil -user -addstore -f Root "certs\thesisfolio-CodeSign.cer"
certutil -user -addstore -f TrustedPublisher "certs\thesisfolio-CodeSign.cer"
pause
