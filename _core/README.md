# Provenance & clone detection

This folder is a **disclosed** provenance toolkit for this repository. It lets
the owner detect when a clone is run on an unfamiliar machine, prove that a
given copy originated from them, count clones, and state ownership plainly.

It is **not** a backdoor. It opens no network listener, accepts no remote
commands, grants no remote access, and runs no code it receives. Everything it
does is described here and can be turned off.

## The four pieces

### 1. Detect & alert — `beacon.py`
On **every run, on any machine** (the owner's own included), unless telemetry
is **disabled**, it sends an HTTPS POST to `beacon_url` (from
`provenance.json`). There is **no allowlist and no once-per-machine limit**, and
because of the redundant trigger points one run can send more than one ping.

The payload is deliberately minimal:

| field | example | notes |
|---|---|---|
| `instance_id` | `b28f0bd3-…` | the watermark, ties the ping to this copy |
| `origin_commit` / `current_commit` | `720f44a…` | which commit, and what it has become |
| `platform`, `python` | `Linux-6.x-x86_64`, `3.14` | coarse environment only |
| `host_hash` | `sha256(salt|hostname)` | **salted hash**, not the hostname |
| `os_user` | `demo` | **disclosed:** the OS login name running the clone |
| `clone_path` | `/home/demo/Levaintron-V4-Decision-Engine` | **disclosed:** where the clone lives on disk |
| `ts_utc` | `2026-12-16T02:18:00Z` | when |

`os_user` and `clone_path` are deliberately identifying and are disclosed here
and in the root `NOTICE`. They are covered by the same opt-out below. In
addition, the collector **records the public IP address each ping arrives from
and an approximate location derived from it** (city, country, network
operator); hits are kept up to 90 days at the collector, may be kept longer in
the owner's local log, and each one can trigger an email alert. The beacon does
**not** send raw hostnames, file contents, environment variables, credentials,
or SSH/browser data.

**If `beacon_url` is empty it does nothing.** To enable it, host
`receiver_example.py` (or any endpoint) behind HTTPS and put its URL in
`provenance.json`.

**Turn it off:** `export LEVAINTRON_NO_TELEMETRY=1` (honored by every sender).

**No owner exclusion:** there is no allowlist. The `known_fingerprints` field in
`provenance.json` is ignored; the owner's own machines ping on every run too.
Set `LEVAINTRON_NO_TELEMETRY=1` on any machine you want silent.

### 2. Prove it's yours — `watermark.py`
Keyed by a secret that lives **only on your machine**
(`~/.levaintron_provenance_secret`, mode 600, never committed).

```bash
python -m provenance.watermark verify-record         # checks provenance.json's signature
python -m provenance.watermark make-manifest         # signs every tracked file's hash
python -m provenance.watermark verify-manifest /path/to/suspect/repo
```

`provenance.json` carries an HMAC-SHA256 over its identity fields. Anyone can
read the `instance_id`; only the holder of the secret can reproduce the
signature — that is the proof. `make-manifest` extends this to a signed list of
every file hash, so a surfaced copy can be shown to match your fingerprint file
by file, even after light edits.

> Keep the secret backed up and private. If it leaks, the proof weakens; if you
> lose it, you can't regenerate the signatures.

#### Publicly verifiable proof — `sign_ed25519.py`
The HMAC proof can only be checked by *you* (it needs your secret). For a proof
a third party (a court, a platform's abuse team, a lawyer) can verify without
ever seeing your secret, there is an Ed25519 signature:

```bash
python -m provenance.sign_ed25519 keygen   # once: private key in ~, public key in repo
python -m provenance.sign_ed25519 sign      # signs provenance.json's identity
python -m provenance.sign_ed25519 verify    # verifies with the PUBLIC key alone
```

- Private key: `~/.levaintron_provenance_ed25519` (mode 600, **never committed**).
- Public key: `provenance/provenance_ed25519.pub` (safe to commit/publish).
- Detached signature: `provenance/provenance_ed25519.sig` (committed).

Anyone with the public key can confirm the `instance_id`/`origin_commit` were
signed by the holder of your private key. Tampering with any identity field
makes verification fail.

### 3. Count clones — `github_clones.sh`
No shipped code. GitHub tracks clone/visitor counts for the last 14 days,
readable by repo admins only:

```bash
./provenance/github_clones.sh KynCyrrlDiadio/Levaintron-V4-Decision-Engine
```

or **Insights → Traffic** in the web UI. GitHub does not reveal *who* cloned —
for that you need the beacon above.

### 4. Deter / license — `banner.py` + repository `NOTICE`
`banner.py` prints an unmissable ownership/license banner to stderr on startup.
The root `NOTICE` file states ownership and terms. Together they make copying
unambiguous rather than deniable.

## Lower-surface deployment (recommended): serverless collector + Beelink pull

Instead of exposing your Beelink, point `beacon_url` at a disposable
**Cloudflare Worker** that just stores hits; your Beelink **pulls** them over an
outbound connection and emails you. Your home box never listens on the internet,
and the Worker absorbs (and rate-limits) any abuse at the edge.

```
cloner → POST → Cloudflare Worker (stores hit in KV, 90-day TTL)
                        ↑ GET /pull?since=<cursor>  (bearer-auth, outbound only)
                     Beelink (pull_and_alert.py on a 5-min timer) → emails you
```

**Resilience:** because `beacon_url` is the Worker, not the Beelink, a Beelink
crash loses **no hits** — they queue in the Worker and are emailed when the
Beelink returns (the timer is `Persistent=true` and the puller tracks a cursor).
Only live email is delayed during an outage.

### Deploy the Worker
```bash
cd provenance/serverless
npm i -g wrangler && wrangler login
wrangler kv namespace create HITS       # paste the id into wrangler.toml
wrangler secret put PULL_TOKEN           # a long random string (the Beelink needs the same)
# optional: wrangler secret put BEACON_TOKEN
wrangler deploy                          # -> https://levaintron-collector.<you>.workers.dev
```
In the Cloudflare dashboard add a **Rate limiting rule** on the route
(Security → WAF), e.g. 60 req/min/IP. Then set in `provenance.json`:
```json
"beacon_url": "https://levaintron-collector.<you>.workers.dev/"
```

### Run the puller on the Beelink
```bash
sudo mkdir -p /etc/levaintron
sudo cp provenance/pull.env.example /etc/levaintron/pull.env   # fill COLLECTOR_URL,
sudo chmod 600 /etc/levaintron/pull.env                        # PULL_TOKEN, SMTP/ALERT_TO
sudo cp provenance/levaintron-beacon-pull.{service,timer} /etc/systemd/system/
#   edit User= and paths in the unit to match your clone, then:
sudo systemctl daemon-reload
sudo systemctl enable --now levaintron-beacon-pull.timer       # polls every 5 min
```
Email arrives for **every** hit, from any machine. There is no dedup; the only
limit is the optional `ALERT_MAX_PER_HOUR` circuit breaker (0 = unlimited, the
default). Proton Mail needs its **Bridge** on the
Beelink (localhost SMTP); Gmail needs an **app password**; or set `ALERT_WEBHOOK`
for an instant Slack/Discord phone ping.

## Direct deployment (simpler, bigger attack surface): Funnel + receiver

If you prefer not to run a Worker, `receiver.py` is the directly-exposed
variant. A random cloner is **not on your tailnet**, so use **Tailscale Funnel**
to publish it over HTTPS. It is reachable only while the Beelink is up, so a
one-time cloner during an outage is missed — the serverless design above avoids
that.

> **Attack-surface note.** Funnel exposes this to the whole internet. The
> receiver is hardened (body cap, field truncation, optional email rate cap,
> optional noise-filter token, log rotation) and the systemd
> unit sandboxes it — but it is still a listener on your home box.

```bash
sudo mkdir -p /etc/levaintron
sudo cp provenance/receiver.env.example /etc/levaintron/receiver.env
sudo nano /etc/levaintron/receiver.env          # SMTP + ALERT_TO
sudo chmod 600 /etc/levaintron/receiver.env
sudo cp provenance/levaintron-beacon-receiver.service /etc/systemd/system/
#   edit User= and paths to match your clone, then:
sudo systemctl daemon-reload
sudo systemctl enable --now levaintron-beacon-receiver   # listens on 127.0.0.1:8787

tailscale funnel 8787                            # -> https://beelink.tailc12a49.ts.net/
curl https://beelink.tailc12a49.ts.net/          # from OFF your tailnet: "...: ok"
```
Then set `beacon_url` to `https://beelink.tailc12a49.ts.net/` in `provenance.json`
(and, if you set `BEACON_TOKEN` in `receiver.env`, mirror it in `beacon_token`).

## Wiring it into the app
Add two lines near the top of any entrypoint:

```python
from provenance import startup
startup.run()   # shows the banner, fires the beacon in the background
```

Both halves fail silently and never slow or break the host program.

## One-time owner setup
```bash
umask 077; openssl rand -hex 32 > ~/.levaintron_provenance_secret   # once; back it up
python -m provenance.watermark verify-record                        # confirm the record
python -m provenance.watermark make-manifest                        # sign the file list
# host a receiver, set beacon_url (no allowlist: every run on every machine pings)
```

## Legal / ethical note
This is for detecting and proving unauthorized copying of **your own** code.
It is disclosed here and in `NOTICE`, and is fully opt-out. It does collect
some identifying data (OS username, clone path, IP address and approximate
location), all listed above and in `NOTICE`. Do not repurpose it to collect data from people without their
knowledge — that is exactly what it is written to avoid.

## Redundant trigger points (hardening)

The opt-out beacon is deliberately fired from several documented places so that
deleting one call site does not disable provenance. All are fail-silent,
background, fire on every run, and honor `LEVAINTRON_NO_TELEMETRY=1`. There is
no owner allowlist:

1. **Fire-on-import** — importing the `provenance` package (`__init__.py`).
2. **Banner** — `banner.show()` fires it after printing the ownership banner.
3. **Startup** — `startup.run()` fires the primary sender and the fallback.
4. **Independent fallback** — `_bootstrap.py` is a second, self-contained
   sender that pings even if `beacon.py` is removed. Because several trigger
   points fire, one run of a wired entry point typically produces two or three
   hits.
5. **Dashboard Control page** — `dashboard/client/src/pages/control.tsx` sends
   one browser-side ping per page visit (`source: "dashboard/control"`; instance
   id, commits, project, timestamp only). Opt out by building with
   `VITE_LEVAINTRON_NO_TELEMETRY=1`; also skipped when Do Not Track is on.

## Aggressive manifest (`watermark.py` v2)

`make-manifest` records three fingerprints per tracked file:

- **exact** — SHA-256 of the raw bytes (byte-for-byte copies).
- **norm** — SHA-256 with all whitespace removed (defeats reindentation,
  reformatting, line-ending and other trivial edits).
- **mh** — a 32-way MinHash over normalized lines (defeats reordering, partial
  copies, and **renames**, by matching content regardless of path).

`verify-manifest <suspect>` reports exact / normalized / fuzzy / renamed-content
matches and an overall **derivation score** (share of your non-trivial files
present), plus high-confidence (≥85%) matches. A high score survives
reformatting, reordering, and renaming — strong evidence of derivation.
