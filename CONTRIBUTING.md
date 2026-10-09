# Contributing

Thanks for helping. Bug reports, protocol findings and pull requests are all welcome.

## Development setup (Windows)

```powershell
git clone https://github.com/OJ101003/OpenSong.git
cd OpenSong
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

Run the tray app from source with `python -m opensong.tray`, and the CLI with
`opensong --help`. Build the installer with `python packaging\build.py`.

## Guidelines

- Keep the tray app light: no UI toolkit, no extra runtime dependencies.
- Protocol changes need a test with real bytes. Mark anything you inferred rather
  than observed as a hypothesis in `docs/RESEARCH.md`.
- **Never commit captures, phone logs, Bluetooth addresses or serial numbers.**
  Replace addresses in test data with placeholders.
- Don't copy code from GPL projects such as GalaxyBudsClient. Protocol facts
  (IDs, UUIDs, byte layouts) are fine; code isn't.

## Reporting a bug

Include your Windows version, the earbuds model, and the log from
`%APPDATA%\OpenSong\opensong.log` (right-click the tray icon > Open log folder).
Check the log for anything you'd rather not share before posting it.
