# Levaintron on node88

User-level systemd services (no root at runtime), running as `dev_driver`
from `~/Levaintron_V1`:

| Unit | What | Port |
|---|---|---|
| `levaintron-mockhub` | fictional local ordering hub | 127.0.0.1:8099 |
| `levaintron-dashboard` | dashboard, `levaintron_demo` DB | 5001 |
| `levaintron-pipeline` | pipeline daemon, **DRY RUN**, against the mock hub | – |

The pipeline's `--mode dry_run` is hard-coded in the unit file because the daemon
defaults to **live** when no mode is given. Going live is a deliberate change to
that unit, not an env tweak.

Postgres is reached over the local unix socket with peer auth as `dev_driver`,
so no database passwords are stored on node88.

## One-time prerequisites (need sudo)

```bash
sudo postgresql-setup --initdb             # skip if it says data already exists
sudo systemctl enable --now postgresql
sudo -u postgres createuser --createdb dev_driver
sudo rm -rf /etc/levaintron                # leftover template from the VM-style deploy.sh
```

Then, as yourself:

```bash
createdb levaintron_demo
psql -q -d levaintron_demo -f demo_data/levaintron_demo.sql
createdb mock_hub_v1                       # the mock hub creates its own tables
```

## Install

```bash
deploy/node88/install.sh
```

Linger is already on for `dev_driver`, so the services start at boot without a login.

## Operate

```bash
systemctl --user status levaintron-dashboard levaintron-pipeline levaintron-mockhub
journalctl --user -u levaintron-pipeline -f
systemctl --user stop levaintron-pipeline   # pause scheduled runs
```

Runtime env lives in `~/.config/levaintron/env` (from `env.example`).
`dashboard/.env` must point at the same DB (`DATABASE_URL=postgresql://dev_driver@/levaintron_demo`,
`PGHOST=/var/run/postgresql`), because it overrides the service env.
