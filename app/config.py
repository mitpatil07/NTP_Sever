"""All tunable settings in one place."""

APP_NAME = "NTP Sync Manager"
APP_VERSION = "2.0.0"

# Network ports (UDP). Both are opened in Windows Firewall automatically.
NTP_PORT = 12300        # real NTP packets (v4) - master's time server
CONTROL_PORT = 12301    # discovery + client reports

# Sync engine
SYNC_INTERVAL_S = 2.0       # how often a client re-checks the master
BURST_SAMPLES = 8           # NTP requests per check (best = lowest delay)
VERIFY_SAMPLES = 4          # re-measure after stepping the clock
SAMPLE_GAP_S = 0.01         # pause between samples in a burst
SAMPLE_TIMEOUT_S = 0.5      # wait for one NTP reply
MAX_ACCEPTABLE_DELAY_S = 0.25   # ignore checks with a worse round-trip
DEADBAND_S = 0.0003         # do not touch the clock if error < 0.3 ms
FAILS_BEFORE_LOST = 3       # failed checks before "not connected"

# Master side
CLIENT_TIMEOUT_S = 12.0     # client considered gone after this silence
UPSTREAM_NTP_HOST = "pool.ntp.org"
UPSTREAM_NTP_PORT = 123
UPSTREAM_SYNC_INTERVAL_S = 64.0  # keep public-pool polling at a conservative rate
RELAY_REGISTER_INTERVAL_S = 10.0
RELAY_MASTER_TIMEOUT_S = 35.0

# Accuracy labels (milliseconds)
EXCELLENT_MS = 1.0
GOOD_MS = 5.0
