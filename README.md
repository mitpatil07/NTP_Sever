# NTP Sync Manager 2.0

Make PC 1 the **master** and the other PCs **clients**. Each client keeps its
clock locked to the master, and the master shows every client's offset live.

## How it works

* **Master** syncs its PC clock from `pool.ntp.org` over NTP (UDP 123), then
  runs its own NTP time server (UDP 12300) and a small control listener
  (UDP 12301) for discovery and client reports. It refreshes its pool time
  every 64 seconds. If the pool is unavailable, it continues serving its local clock.
* **Client** asks the master for the time 8 times (best = lowest network delay),
  calculates its offset with the standard NTP formula, and **steps its own clock**
  with sub-millisecond precision (`GetSystemTimePreciseAsFileTime` +
  `NtSetSystemTime`). It repeats every 2 seconds (changeable), so drift never
  builds up. After each correction it measures again and shows the leftover error.
* Windows Time service is paused on clients while connected (so it cannot fight
  the app) and restarted on Disconnect / close.

## Use

1. Build once on Windows: double-click `build_windows.bat` -> `dist\NTPSyncManager.exe`
   (the exe asks for Administrator automatically).
2. Copy the same exe to all PCs.
3. **PC 1:** choose **MASTER** -> **Start Master**. Note the local IP shown.
4. **Other PCs:** choose **CLIENT** -> **Find Master** -> **Yes** (or type the IP and press
   **Connect**). Clients continue to sync from the master, not the public pool.
5. Check: "Connected to master: YES", small offset (e.g. +0.04 ms), and the live
   clocks show the same milliseconds. The master's table lists every client.

Run from source instead: `pip install -r requirements.txt`, then `python main.py`
(as Administrator).

## Accuracy - what to expect

| Network | Typical result |
|---|---|
| LAN cable / same switch | well under 1 ms |
| Good Wi-Fi | about 1-3 ms, sometimes more |

Nobody can promise *exactly* identical milliseconds: network delay varies and the
two directions of a packet are not always equal. The app shows the real measured
offset and round trip so you can see what you actually get. For best results use
cable and keep the master PC idle.

## Network notes

* All PCs on the same network/subnet. Turn off "AP/client isolation" in the router.
* The master needs internet access to sync from `pool.ntp.org` over outbound UDP 123.
* Firewall: the app adds one inbound rule for itself (UDP, local subnet only).
* If **Find Master** fails (some routers block broadcast) it scans the /24 subnet
  automatically; otherwise type the master IP.
* Clients are removed from the master list after ~12 s of silence.

## Project layout

```
main.py              start the app
app/config.py        ports, intervals, thresholds
app/clock.py         precise clock read + set (Windows)
app/protocol.py      NTP packets + discovery messages
app/master.py        time server + client registry
app/client.py        sync engine (measure, correct, report)
app/discovery.py     find the master (broadcast + subnet scan)
app/system.py        admin, firewall, Windows Time service, settings
app/ui/              window + styles
tests/               python -m unittest discover -s tests
```

## Undo

Closing the app restarts the Windows Time service if it paused it. Remove the
firewall rule with:
`netsh advfirewall firewall delete rule name="NTP Sync Manager"`

## Cross-network relay setup

For devices on different Wi-Fi, LAN, or home networks, run the included UDP relay
on a public server:

```powershell
python -m app.relay --bind 0.0.0.0 --ntp-port 12300 --control-port 12301 --token YOUR_SECRET
```

Open UDP ports `12300` and `12301` on the relay server firewall/security group.
Use a stable relay hostname or public IP and a strong token.

On the master:

1. Select **MASTER**.
2. Enable **Relay this master to devices on other networks**.
3. Enter the relay hostname/IP and the same token.
4. Start the master.

On each client:

1. Enter the relay hostname/IP in **Relay host**.
2. Use **Find Master** or enter the relay hostname in the master IP field.
3. Connect normally.

The relay receives no system-clock authority; it only forwards NTP packets and
client status. The master remains the time source. No router port forwarding is
required on the master or client networks.
