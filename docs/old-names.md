# The old name, and where it stays

Until version 0.2 this project was called F1 Data Center, its folder `F1_datacenter`, and its package and command `f1dc`. Today they are Racing Data Center, `Racing_data_center` and `rdc`.

A few places keep the old name on purpose. Don't "correct" them:

| Name | Where | Reason |
|---|---|---|
| `F1DCRAW` | the first bytes of each recording | Without them, no recording made so far could be read |
| `.f1raw` | the ending of each recording | The same |
| `0483:F1DC` | the USB ID of the Wheelbase | It is in the wheel's firmware, and the app finds the Wheelbase by it |
| F1DC Wheel Serial Protocol | the title of [`wheel-protocol.md`](wheel-protocol.md) | The wheel's documents refer to it |
| `C:\F1Data` | the data folder | Moving it brings nothing and could lose drives |
| `F1DC_DATA_DIR`, `F1DC_ALLOW_SYNC_ROOT` | `src/rdc/config.py` | The app stops and names the new setting. Otherwise drives could be saved in another folder without a word |
| "F1 Data Center - Record" and "- Library", `f1dc.cli.main` | `tools/install_shortcut.ps1` | To find and remove the old shortcuts |
| `REQ-F1DC-…` | `STUDY_REQUESTS.md` | The numbers are used outside this repo |

Specs 001 to 010 and the entries of older versions in the changelog also keep it: they say how it was.

`tests/contract/test_names.py` fails when the old name appears anywhere else.
