# Third-Party Notices

thesisfolio is licensed under the MIT License (see `LICENSE`). The Windows installer bundles or depends on
the following third-party components. Their licenses remain their own; this file summarizes them with the
versions used for the v0.1.1 build. For full license texts, refer to each project's repository.

## Bundled in the v0.1.1 installer

| Component | Version | License | Project |
|---|---|---|---|
| Python (CPython) | 3.13.18 | PSF License 2.0 | https://www.python.org/ |
| python-build-standalone | 3.13 build | MPL-2.0 (build scripts) / PSF (CPython) | https://github.com/astral-sh/python-build-standalone |
| Node.js | 26.x | MIT | https://nodejs.org/ |
| pi coding agent (`@earendil-works/pi-coding-agent`) | 1.10.0 | MIT | https://github.com/earendil-works/pi |
| pi-web (`@agegr/pi-web`) | 0.23.0 | MIT | https://github.com/agegr/pi-web |
| pi-web-access | 0.49.0 | MIT | https://github.com/nicobailon/pi-web-access |
| pi-ask-user (`@agegr/pi-ask-user`) | 0.2.0 | MIT | https://github.com/agegr/pi-web |
| vn.py (`vnpy`) | 4.5.0 | MIT | https://github.com/vnpy/vnpy |
| vnpy_portfoliostrategy | 1.3.0 | MIT | https://github.com/vnpy/vnpy_portfoliostrategy |
| DuckDB | 2.0.1 | MIT | https://github.com/duckdb/duckdb |
| TA-Lib | 0.8.4 | BSD-3-Clause | https://github.com/TA-Lib/ta-lib-python |
| AKShare | 1.20.82 | MIT | https://github.com/akfamily/akshare |
| AKTools | 0.1.14 | MIT | https://github.com/akfamily/aktools |
| pandas | 3.x | BSD-3-Clause | https://github.com/pandas-dev/pandas |
| NumPy | 2.x | BSD-3-Clause | https://github.com/numpy/numpy |
| Plotly | 7.x | MIT | https://github.com/plotly/plotly.py |
| psutil | 7.x | BSD-3-Clause | https://github.com/giampaolo/psutil |
| python-docx | 1.x | MIT | https://github.com/python-openxml/python-docx |
| python-pptx | 1.x | MIT | https://github.com/scanny/python-pptx |
| openpyxl | 3.x | MIT | https://foss.heptapod.net/openpyxl/openpyxl |
| XlsxWriter | 3.x | BSD-2-Clause | https://github.com/jmcnamara/XlsxWriter |
| matplotlib | 3.x | PSF-based (Matplotlib License) | https://github.com/matplotlib/matplotlib |
| MarkItDown | 0.x | MIT | https://github.com/microsoft/markitdown |
| MCP SDK (`mcp`) | 2.x | MIT | https://github.com/modelcontextprotocol/python-sdk |
| Inno Setup | 6.7.4 | Inno Setup License | https://jrsoftware.org/isinfo.php |

Additionally the portable Python environment includes transitive dependencies of the packages above
(FastAPI, Uvicorn, Typer, Pydantic, requests, BeautifulSoup4, lxml, Pillow, fonttools, etc.), each under its
own permissive license (MIT / BSD / Apache-2.0). The full list is available in the installer's
`python/Lib/site-packages/` directory metadata.

## Third-party package index used by the bundled pi plugins

| Package | Version | License |
|---|---|---|
| `pi-web-access` (and its dependencies: `unpdf`, `undici`, `p-limit`, `defuddle`, `linkedom`, `turndown`, `promise.try`, `@mozilla/readability`, `@modelcontextprotocol/sdk`, …) | 0.49.0 | MIT (deps: MIT / Apache-2.0 / BSD) |
| `@agegr/pi-ask-user` | 0.2.0 | MIT |

## Not derived from

Office document skills in `pi/quantstudio/skills/` are original instructions written for this project and do
not copy the Anthropic skills repository. `research_desk/channels.tsv` lists publicly available websites and
feeds; all trademarks and content belong to their respective owners.

## Self-signed code signing

The v0.1.1 installer and bundled executables are signed with a self-signed certificate
(`CN=QuantStudio Self-Signed Code Signing`, public key at `certs/QuantStudio-CodeSign.cer`).
The private key is not distributed. Users can import the public certificate into their trust store
via `信任证书.cmd` / the first-run wizard if they wish to see the publisher as trusted.
