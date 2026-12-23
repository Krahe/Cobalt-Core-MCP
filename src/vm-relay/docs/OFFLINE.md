# The local runtime

The five Windows buttons use Windows PowerShell 5.1 for the one-time runtime preparation. They do not change execution policy, install a system interpreter or run pip. The packaged relay uses an isolated copy of x64 Python in its own `runtime` directory. This is independent of any installation required by the game itself.

If the host can reach Python.org and PyPI’s file host, allow the download once in Host Setup. It copies only the four verified upstream files into the dedicated share’s `packages` folder. When you run Connect VM, enter that share’s location first. The VM checks the hashes independently, then installs its runtime locally. If the share has all four packages, the relay needs no VM internet connection. The game, its own setup and your AI client have separate requirements.

If the host must also stay offline, make a folder called `packages` next to **Prepare Runtime.cmd** on that machine. Copy all four original files from the links below into it. Keep the exact names, including the extensions. Do not extract the files yourself.

- [python-3.14.11-embed-amd64.zip](https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip)
- [cryptography-51.0.1-cp311-abi3-win_amd64.whl](https://files.pythonhosted.org/packages/18/83/bf4889a36372945397435ab22b9129de03c8c3c6ae5f511fdb160e97797f/cryptography-51.0.1-cp311-abi3-win_amd64.whl)
- [cffi-2.1.1-cp314-cp314-win_amd64.whl](https://files.pythonhosted.org/packages/a7/06/1c3e01e3ba14c39f6d10bfbac52753b7e22259e38088e5cfe1d704918690/cffi-2.1.1-cp314-cp314-win_amd64.whl)
- [pycparser-3.12-py3-none-any.whl](https://files.pythonhosted.org/packages/b6/ae/315bbeee126a769cbde43cf4908acb4b40408d8bf8bbf334dd7368d8dadf/pycparser-3.12-py3-none-any.whl)

Run the usual button. Preparation checks every archive against the SHA-256 value in Prepare Runtime.cmd, tests imports, and promotes the staging folder only after success. If a file differs, get a fresh copy from its official source. If the runtime directory was damaged or partially restored, use a fresh extraction. Do not disable security software or change execution policy.

Third-party projects and notices are provided by their respective publishers. See [Python](https://www.python.org/downloads/release/python-31411/), [cryptography](https://pypi.org/project/cryptography/51.0.1/), [cffi](https://pypi.org/project/cffi/2.1.1/) and [pycparser](https://pypi.org/project/pycparser/3.12/). Installed notices remain under runtime. The relay ZIP contains the installer and application source only.
