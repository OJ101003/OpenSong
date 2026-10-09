# Hardware test plan

You need Galaxy Buds2 or newer, paired once with the PC and once with the phone.
Run commands from the repo with the venv active (`.venv\Scripts\activate`).
Record the results under each step.

## 1. Transport

```
opensong devices                      # buds listed?
opensong services <BUDS>              # expect 2e73a4ad-… (manager) and f8620674-… (SMEP) with channels
opensong monitor <BUDS> --seconds 15 --manager-info
```
Expected: `EXTENDED_STATUS_UPDATED` and `STATUS_UPDATED` frames with valid CRCs.

## 2. Reproduce the gate (baseline)

1. Buds connected to the phone and playing music.
2. `opensong audio connect <BUDS>` on the PC.
3. Expected without the unlock: one of the two hosts is kicked off (reason 0xA9).
   **Note which one.** That tells us whether the gate releases the new peer or the old one.

## 3. Unlock

1. Reconnect the phone. Put the PC in the state from step 2.
2. `opensong -v unlock <BUDS>` → expect `asVer=2`.
3. `opensong audio connect <BUDS>`. Both hosts should now stay connected.
4. Play on the phone, then on the PC: does audio follow? Watch
   `opensong monitor <BUDS>` for `MULTIPOINT_INFO` (streaming mask, focus).
5. Put the buds in the case, take them out, repeat 3. Expected: the unlock was lost and
   is needed again.

## 4. Non-Samsung phone (most important open question)

Repeat step 3 with a Pixel or iPhone instead of the Galaxy phone. Does the
non-Samsung phone (asVer 0) survive when only the PC has asVer 2?

## 5. Hand-off mode between two agents

On two Windows/Linux machines:
```
opensong init --device <BUDS>=Buds --mode handoff           # machine A, prints a key
opensong init --device <BUDS>=Buds --mode handoff --key KEY # machine B
opensong agent                                              # on both
```
- Play media on A → buds go to A.
- Play media on B while A is idle → buds move to B within ~3 s.
- Play on B while A is still playing → expect DENY (buds stay on A).
- Start a call on B (mic open) while A plays media → buds move to B.

## 6. Capture a Samsung switch (for Phase 2)

On a Galaxy phone: Developer options → Enable Bluetooth HCI snoop log. Switch the
buds between the phone and another Galaxy device a few times. Then:
```
adb bugreport bug.zip      # extract FS/data/misc/bluetooth/logs/btsnoop_hci.log
opensong decode-capture btsnoop_hci.log --raw > switch.txt
```
