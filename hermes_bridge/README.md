# hermes_bridge — chat and voice order commands

A Discord assistant (Hermes Agent) that can cancel or fix one product's order
for one delivery date, by working the dashboard's **Order Commands** card.

```
Discord (text or voice message)
   -> Hermes Agent            (its own tools switched off)
      -> order_commands_mcp.py   six fixed tools, over MCP stdio
         -> headless browser on <dashboard>/control, Order Commands card
            -> dashboard routes -> order_pins / pipeline (unchanged)
```

The tool server imports nothing from this repository, so it can run under an
account that cannot read the project folder or its credentials.

| File | Purpose |
|---|---|
| `order_commands_mcp.py` | The tool server: `list_products`, `read_grid`, `preview_change`, `confirm_change`, `list_pins`, `pipeline_status` |
| `operator_instructions.md` | How the assistant must behave; give it to Hermes as its instructions |
| `hermes_config.example.yaml` | Starting point for `~/.hermes/config.yaml` |
| `requirements.txt` | Python packages for the tool server |

## Safety properties

- A change is saved only by `confirm_change`, and only if it repeats exactly
  the product, date and quantity of the preview currently on screen.
- Order sizes, locked dates, the noon submit pause and "one run at a time" are
  enforced by the dashboard and the pipeline, not by the assistant.
- The tool server holds one secret, the dashboard's pipeline token. It is
  passed in the server's environment and never appears in a prompt or a reply.

## Try a tool by hand

```bash
python3 -m venv venv && venv/bin/pip install -r requirements.txt
LEVAINTRON_DASHBOARD_URL=http://127.0.0.1:5000 LEVAINTRON_API_TOKEN=... \
  venv/bin/python order_commands_mcp.py --call read_grid '{"product_id": "500101"}'
```

Chrome (or Chromium) and a matching chromedriver must be installed.

## Install on the production machine (own account)

Run as an administrator:

```bash
sudo useradd -m -s /bin/bash hermes
sudo loginctl enable-linger hermes          # lets its user service run without a login
sudo install -d -o hermes -g hermes /home/hermes/levaintron-bridge
sudo install -o hermes -g hermes -m 644 hermes_bridge/order_commands_mcp.py \
     hermes_bridge/requirements.txt hermes_bridge/operator_instructions.md \
     hermes_bridge/hermes_config.example.yaml /home/hermes/levaintron-bridge/
```

Then as the `hermes` account (`sudo -iu hermes`):

```bash
cd ~/levaintron-bridge
python3 -m venv venv && venv/bin/pip install -r requirements.txt
# check the tools reach the dashboard before involving Hermes:
LEVAINTRON_DASHBOARD_URL=http://127.0.0.1:5000 LEVAINTRON_API_TOKEN=... \
  venv/bin/python order_commands_mcp.py --call pipeline_status

# install Hermes Agent (see its README for the current command), then:
hermes gateway setup                        # choose Discord, paste the bot token
cp hermes_config.example.yaml ~/.hermes/config.yaml   # then edit the token line
chmod 600 ~/.hermes/config.yaml ~/.hermes/.env
hermes tools                                # switch everything off for Discord except levaintron_orders
hermes gateway install && hermes gateway start
```

Check that the account is really separate: `sudo -u hermes ls /home/demo`
and `sudo -u hermes cat /etc/levaintron/env` should both be refused.
