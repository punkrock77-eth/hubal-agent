# Installing Hubal Agent

Hubal Agent needs **Python 3.10 or newer** and nothing else. It uses
only the Python standard library: no `pip install` of dependencies,
no API keys for the default scan/paper modes.

Check your Python version first:

```bash
python3 --version    # Linux/macOS
py --version         # Windows
```

If that prints something older than 3.10, install a current Python
from https://www.python.org/downloads/ (Windows: tick
"Add python.exe to PATH" in the installer).

## Linux

```bash
sudo apt update && sudo apt install -y git python3   # Debian/Ubuntu
git clone https://github.com/punkrock77-eth/hubal-agent
cd hubal-agent
python3 main.py                    # sample scan, offline
python3 main.py --live             # live public markets, read-only
python3 -m unittest discover -s tests -v
```

Fedora: `sudo dnf install git python3`. Arch: `sudo pacman -S git python`.

## macOS

```bash
xcode-select --install             # provides git (skip if installed)
brew install python@3.12           # or use python.org installer
git clone https://github.com/punkrock77-eth/hubal-agent
cd hubal-agent
python3 main.py
python3 main.py --live
python3 -m unittest discover -s tests -v
```

## Windows (PowerShell)

```powershell
winget install Git.Git Python.Python.3.12
git clone https://github.com/punkrock77-eth/hubal-agent
cd hubal-agent
py main.py
py main.py --live
py -m unittest discover -s tests -v
```

No git? Download the ZIP from the GitHub repo page
(**Code -> Download ZIP**), unzip it, and run the same `main.py`
commands inside the folder.

## Optional: install as a CLI command

```bash
pip install .            # from the repo root; still zero dependencies
hubal-agent --live
hubal-agent --live --mode paper --prob-band 0.79 0.97
```

## Modes recap

```bash
python3 main.py --live                          # scan (default, read-only)
python3 main.py --live --mode paper             # + local paper ledger
python3 main.py --live --prob-band 0.79 0.97    # favourite band only
python3 main.py --config examples/config.example.json --live
python3 main.py --backtest                      # sample backtest
python3 main.py --backtest-live                 # public historical data
```

Auto-trade is opt-in and ships without an order implementation; it
refuses safely. See README "Modes" and SECURITY.md before touching it.

## Environment variables

Only relevant if you write your own auto-trade adapter. Set them in
your shell, never in code, config files, or git:

```bash
export PREDICTION_MARKET_API_KEY="your-own-key"
export PREDICTION_MARKET_API_SECRET="your-own-secret"
# export PREDICTION_MARKET_PRIVATE_KEY="your-own-key"
export PREDICTION_MARKET_KILL_SWITCH=1   # halts auto-trade immediately
```

Windows PowerShell: `$env:PREDICTION_MARKET_KILL_SWITCH = "1"`.
See `.env.example` for the names (never put real values in that file).

## MCP server (Claude Desktop, Cursor, other MCP clients)

Hubal Agent ships a small MCP server (`mcp_server.py`, stdio
transport, standard library only). It exposes read-only tools to MCP
clients:

- `hubal_scan` — scan sample or live public markets, signals only
- `hubal_paper_scan` — scan + record to the local paper ledger
- `hubal_backtest` — sample backtest per venue (synthetic, labelled)
- `hubal_modes` — explain scan / paper / auto-trade and the gates

There is **no auto-trade MCP tool**, on purpose: an MCP client must
not be able to place orders through this server.

Test it by hand first (it speaks newline-delimited JSON-RPC):

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"hubal_scan","arguments":{"live":false,"top":2}}}' \
  | python3 mcp_server.py
```

### Claude Desktop

Edit `claude_desktop_config.json`
(macOS: `~/Library/Application Support/Claude/`,
Windows: `%APPDATA%\Claude\`) and add, using your real clone path:

```json
{
  "mcpServers": {
    "hubal-agent": {
      "command": "python3",
      "args": ["/absolute/path/to/hubal-agent/mcp_server.py"]
    }
  }
}
```

Windows: use `"command": "py"` and a path like
`"C:\\Users\\you\\hubal-agent\\mcp_server.py"`.
Restart Claude Desktop; the `hubal_*` tools should appear. Ask it to
"scan live prediction markets in the 79-97% band with hubal_scan".

### Cursor

Create `.cursor/mcp.json` in your project (or edit the global MCP
config in Cursor settings):

```json
{
  "mcpServers": {
    "hubal-agent": {
      "command": "python3",
      "args": ["/absolute/path/to/hubal-agent/mcp_server.py"]
    }
  }
}
```

### Other MCP clients

Any client that supports stdio MCP servers works the same way:
command `python3`, args `["/absolute/path/to/hubal-agent/mcp_server.py"]`.
No environment variables are needed for scan/paper tools.

## Troubleshooting

- **`python3: command not found` (Windows)** — use `py` instead, or
  reinstall Python with "Add to PATH" ticked.
- **`SyntaxError` on start** — your Python is older than 3.10.
  Check `python3 --version` and upgrade.
- **Live scan prints `FAILED` for a venue** — that public API is
  unreachable or rate-limiting you. The agent falls back to sample
  data and says so. Wait a minute and retry; do not hammer the API
  (the client already rate-limits itself to one request per 0.5 s
  per host).
- **Everything is `SKIP`** — normal. Edge threshold is 3 probability
  points and markets are usually well calibrated. Lower it only to
  see mechanics: `--min-edge 0.01`. A signal is not proof of edge.
- **`auto-trade refused: ...`** — working as designed. Read the
  refusal: it names the exact gate (acknowledgement, credentials,
  kill switch, missing adapter). See SECURITY.md.
- **MCP tools do not appear in the client** — check the path in the
  config is absolute and correct, run the manual JSON-RPC test above,
  then restart the client. On Windows use `py` as the command.
- **Paper ledger growing** — it is a local JSONL file at
  `logs/paper_ledger.jsonl`, git-ignored. Delete or rotate it freely.
