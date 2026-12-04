# Changelog

## 0.1.1 (2026-12-04)

- Fix: after earbuds had been disconnected for a while, the tray app lost track of
  them and connecting failed with "no Bluetooth audio endpoint matches". Windows
  marks a disconnected headset's audio output as "not present" after a short time;
  OpenSong now still finds and reconnects it.
- `opensong audio list` shows each output's real state, including "absent".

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
