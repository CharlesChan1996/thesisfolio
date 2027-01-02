# 安装包构建说明

`thesisfolio.iss` 是 Inno Setup 6 脚本，把 `dist-src/`（便携运行时 + 本仓库代码）打成单 exe。

## 安装包内布局

```
thesisfolio/  (= dist-src 内容)
├── python/      便携 Python 3.13：vnpy 4.5 + vnpy_portfoliostrategy + vnpy_duckdb + duckdb + ta-lib
│                + akshare + aktools + python-docx / python-pptx / openpyxl / xlsxwriter / matplotlib
│                + markitdown mcp pandas numpy plotly psutil
├── runtime/     便携 Node 26 + pi-web 0.23.0
├── pi-agent/    PI_CODING_AGENT_DIR：settings.json / mcp.json / packages（thesisfolio, pi-ask-user, pi-web-access）
├── thesisfolio/ strategies/ configs/ reference/ scripts/ config/ workbench/ .vntrader/
├── certs/       自签名证书公钥
└── *.cmd        启动量化工作台（唯一日常入口）/ 启动旧版工作台（回退）/ 停止量化工作台 / 首次运行向导 / 数据导入向导 / 更新数据 / 运行回测 / 环境自检 / 信任证书
```

## 构建步骤（Windows）

1. `dist-src/` 准备：
   - 便携 Python：`uv python install 3.13 --install-dir <dir>` → 复制 `cpython-3.13.x-windows-x86_64-none/` 到 `dist-src/python/`，删除 `Lib/EXTERNALLY-MANAGED`，用 `uv pip install --python dist-src/python/python.exe` 安装上述依赖 + `vnpy_duckdb`。
   - 便携 Node：复制 `C:\Program Files\nodejs` 到 `dist-src/runtime/node/`；复制 `@agegr/pi-web` 到 `dist-src/runtime/pi-web/`。
   - pi：复制 `~/.pi/agent/install/releases/<ver>` 与 `bin/{pi-launcher.js,pi.cmd,pi.ps1,fd.exe,rg.exe}` 到 `dist-src/pi-agent/`；`settings.json` 使用本仓库 `pi/settings.template.json`（packages 指向 `./packages/*`），`mcp.json` 使用 `pi/mcp.template.json`。
   - 第三方插件：`npm pack pi-web-access@0.49.0` 解压到 `dist-src/pi-agent/packages/pi-web-access` 并 `npm install --omit=dev`；`@agegr/pi-ask-user@0.2.0` 解压到 `packages/pi-ask-user`。
   - 复制本仓库代码（`thesisfolio/`、`scripts/`、`strategies/`、`configs/`、`reference/`、`config/settings.toml`、`.vntrader/vt_setting.json`、`certs/*.cer`、根目录 `*.cmd`）。
2. 编译：`ISCC.exe installer\thesisfolio.iss`（输出 `installer/output/thesisfolio-Setup-<版本>-x64.exe`）。
3. 签名（可选，自签或正式证书）：
   ```bat
   signtool sign /fd sha256 /td sha256 /tr http://timestamp.digicert.com ^
     /f certs\thesisfolio-CodeSign.pfx /p <password> ^
     installer\output\thesisfolio-Setup-0.4.9-x64.exe
   ```
   > 私钥 `*.pfx` 不入库；官方构建的证书公钥在 `certs/thesisfolio-CodeSign.cer`，用户可通过首次运行向导或 `信任证书.cmd` 导入信任。
4. 发布：`scripts/release.ps1`（本地打包→签名→SHA256→`gh release create`）。

## 说明

- 安装包**不包含行情数据**（数据由用户用 `数据导入向导.cmd` 通过 AKShare 下载，存为 Parquet 到 `data/bars/`）。
- Inno Setup 语言为英文（未打包中文 isl）；应用内快捷方式名称为中文。

- v0.4.9 起桌面只留一个日常入口（thesisfolio 工作台）；旧版回退、停止、回测只在开始菜单。`release.ps1` 打包前跑 `scripts/check_bundle.py --mode installer` 核对随包内容（含 `workbench/`），缺件不打包；升级不删 `data/`（`uninsneveruninstall`），凭据与会话不进安装包。
