# Changelog

## 0.1.0 (2026-10-08)

First release.

- Windows tray app: left-click or **Ctrl+Alt+B** brings your Bluetooth earbuds to
  the PC or releases them to your other device. Right-click for options.
- Galaxy Buds2 and newer: the PC registers itself as an Auto Switch peer after every
  connect, so the buds stay connected to both the PC and your phone.
- Per-user installer (no admin rights), autostart, uninstall from Settings > Apps.
- `opensong` command-line tool for reverse engineering: decode frames, read buds
  state and the Auto Switch peer table, monitor channels, decode Android HCI logs.
- Experimental LAN agent for negotiating hand-offs between several computers.
