#!/usr/bin/env python3
"""Email summary for a Tray Balancer run. Reuses pipeline_notifier.send_email
(SMTP creds from /etc/levaintron/env)."""

import html
import logging
from datetime import datetime

try:
    from .pipeline_notifier import send_email
    from .tray_balancer_math import PRODUCT_NAMES, FILLER_STORES
except ImportError:
    from pipeline_notifier import send_email
    from tray_balancer_math import PRODUCT_NAMES, FILLER_STORES

logger = logging.getLogger(__name__)


def format_text(result: dict) -> str:
    lines = []
    sku = result.get('sku')
    mode = result.get('mode', '?').upper()
    label = result.get('product_label') or sku
    lines.append(f"Levaintron Tray Balancer — {label} — {mode}")
    lines.append(f"Run at: {result.get('run_at', datetime.now().isoformat(timespec='seconds'))}")
    if result.get('target_date'):
        if result.get('off_schedule'):
            lines.append(f"Target column: {result['target_date']} ({result.get('target_dow')}) — read from the grid; "
                         f"the hub's lock front is OFF the usual schedule (calendar rule expected "
                         f"{result.get('expected_date')})")
        else:
            lines.append(f"Target column: {result['target_date']} ({result.get('target_dow')}) "
                         f"[nearest adjustable on the grid; matches the usual schedule]")
    plan = result.get('plan') or {}
    if plan:
        lines.append(f"Tray factor: {plan.get('tray_factor')}   "
                     f"Column total F.O.: {plan.get('total_fo')}   "
                     f"Shortfall: {plan.get('shortfall')}   Status: {plan.get('status')}")
        if result.get('grand_total_fo') is not None:
            lines.append(f"Grand Totals check: {result['grand_total_fo']} (summed rows {result.get('summed_fo')})")
        lines.append("")
        lines.append("Column rows (store / S.O. / ADJ / F.O. / adjustable):")
        for r in plan.get('rows', []):
            if r.get('store_id') == '__unseen__':
                continue
            name = r.get('store_name') or r.get('store_id')
            lines.append(f"  {r['store_id']} {name[:32]:<32} SO={r['so']:>3} ADJ={r['adj']:>4} FO={r['fo']:>3} "
                         f"{'adj' if r['adjustable'] else 'locked'}")
        lines.append("")
        if plan.get('writes'):
            lines.append("Planned filler:" if plan.get('action') != 'subtract' else "Planned removal of excess filler:")
            for w in plan['writes']:
                lines.append(f"  {w['store_name']}: ADJ {w['current_adj']} -> {w['new_adj']} ({w['delta']:+d})")
        for n in plan.get('notes', []):
            lines.append(f"  note: {n}")
    lines.append("")
    if result.get('dry_run'):
        lines.append(f"DRY RUN — nothing written (would write {result.get('would_write', 0)} cells)")
    else:
        lines.append(f"Written: {result.get('written', 0)}   Failed: {result.get('failed', 0)}   "
                     f"Submitted: {result.get('submitted', False)}")
        for w in result.get('writes', []):
            flag = 'OK ' if w.get('success') else 'ERR'
            lines.append(f"  [{flag}] {w.get('store_name')}: wrote {w.get('value_written')} "
                         f"read-back {w.get('value_read_back')} {w.get('error', '')}")
    if result.get('error'):
        lines.append(f"\nERROR: {result['error']}")
    return "\n".join(lines)


def send_balancer_summary(result: dict) -> bool:
    plan = result.get('plan') or {}
    status = plan.get('status') or ('error' if result.get('error') else 'n/a')
    tag = 'OK' if result.get('success') else 'ATTN'
    writes = plan.get('writes') or []
    detail = ", ".join(f"{w['store_name'].split()[0]} +{w['delta']}" for w in writes) if writes else status
    subject = (f"[Levaintron] Tray balancer {result.get('sku')} {result.get('target_dow', '')} "
               f"{result.get('target_date', '')} — {detail} [{tag}/{result.get('mode', '?')}]")
    text = format_text(result)
    logger.info("Balancer summary:\n" + text)
    return send_email(subject, text)


def _one_liner(result: dict) -> str:
    """'500201: Pantry Demo +9, GROCERY DEMO +8' / '500202: balanced' / '500203: ATTN <error>'."""
    sku = result.get('sku')
    plan = result.get('plan') or {}
    if result.get('error'):
        return f"{sku}: ATTN {result['error'][:60]}"
    writes = plan.get('writes') or []
    if writes:
        parts = ", ".join(f"{w['store_name'].split()[0]} {w['delta']:+d}" for w in writes)
        if result.get('dry_run'):
            return f"{sku}: would {parts}"
        if not result.get('success'):
            return f"{sku}: ATTN write/submit failed ({parts})"
        return f"{sku}: {parts}"
    return f"{sku}: {plan.get('status', 'n/a').replace('_', ' ')}"


def send_balancer_run_summary(results: list) -> bool:
    """One email covering every SKU balanced in this run."""
    if not results:
        return False
    mode = results[0].get('mode', '?')
    target = next((r.get('target_date') for r in results if r.get('target_date')), '')
    dow = next((r.get('target_dow') for r in results if r.get('target_dow')), '')
    any_attn = any(r.get('error') or (r.get('plan') and not r.get('success')) for r in results)
    subject = (f"[Levaintron] Tray balancer {dow} {target} — "
               + " | ".join(_one_liner(r) for r in results)
               + f" [{'ATTN' if any_attn else 'OK'}/{mode}]")
    text = ("\n\n" + "=" * 72 + "\n\n").join(format_text(r) for r in results)
    logger.info("Balancer run summary:\n" + text)
    try:
        html_body = format_run_html(results)
    except Exception as e:  # never let the pretty version block the plain one
        logger.warning(f"HTML summary failed ({e}); sending text only")
        html_body = None
    return send_email(subject, text, html_body)


# ── HTML (same stylesheet as pipeline_notifier.format_summary_html) ──────────

_CSS = """<html><head><style>
        body { font-family: Arial, sans-serif; margin: 20px; color:#222; }
        h1 { color:#333; border-bottom:2px solid #6f4e37; padding-bottom:8px; }
        .meta { color:#555; font-size:13px; }
        .product { background:#f8f9fa; padding:12px 15px; margin:12px 0;
                   border-radius:5px; border-left:4px solid #6f4e37; }
        .pname { font-size:16px; font-weight:bold; }
        table { border-collapse:collapse; width:100%; margin:8px 0; font-size:13px; }
        th,td { border:1px solid #ddd; padding:5px 9px; text-align:left; }
        th { background:#6f4e37; color:#fff; }
        .order { color:#28a745; font-weight:bold; }
        .remove { color:#c0392b; font-weight:bold; }
        .hold { color:#777; }
        .burger_joint { color:#8a5a2b; }
        .fail-banner { background:#f8d7da; border:2px solid #dc3545; padding:12px;
                       margin:14px 0; border-radius:5px; }
        .fail-banner h2 { color:#721c24; margin:0 0 6px 0; }
        .err-banner { background:#fff3cd; border:2px solid #ffc107; padding:12px;
                      margin:14px 0; border-radius:5px; }
        .stfail { color:#dc3545; font-weight:bold; }
        .stok { color:#28a745; }
        .note { color:#856404; font-size:12px; }
        .footer { margin-top:24px; padding-top:10px; border-top:1px solid #ddd;
                  color:#666; font-size:12px; }
    </style></head><body>"""


def _esc(x) -> str:
    return html.escape(str(x if x is not None else ''))


def _pname(r: dict) -> str:
    sku = r.get('sku', '')
    label = r.get('product_label') or ''
    name = label.split(' - ', 1)[1].strip() if ' - ' in label else PRODUCT_NAMES.get(sku, '')
    return f"{name} ({sku})" if name else sku


def format_run_html(results: list) -> str:
    H = [_CSS, "<h1>Levaintron Tray Balancer</h1>"]
    mode = (results[0].get('mode') or '?').upper() if results else '?'
    run_at = next((r.get('run_at') for r in results if r.get('run_at')), '')
    target = next((r.get('target_date') for r in results if r.get('target_date')), '')
    dow = next((r.get('target_dow') for r in results if r.get('target_dow')), '')
    n_ok = sum(1 for r in results if r.get('success'))
    pcs = sum(abs(w.get('delta', 0)) for r in results for w in (r.get('plan') or {}).get('writes', [])
              if not r.get('dry_run'))
    fails = sum(r.get('failed') or 0 for r in results)
    submitted = any(r.get('submitted') for r in results)
    H.append(f'<p class="meta"><b>Run:</b> {_esc(str(run_at).replace("T", " "))} &nbsp;|&nbsp; '
             f'<b>Generated:</b> {datetime.now().strftime("%Y-%m-%d %H:%M:%S")} &nbsp;|&nbsp; '
             f'<b>Mode:</b> {_esc(mode)} &nbsp;|&nbsp; '
             f'<b>Target column:</b> {_esc(dow)} {_esc(target)}</p>')
    H.append(f'<p class="meta"><b>{n_ok}/{len(results)}</b> products ok &nbsp;|&nbsp; '
             f'<b>{pcs} pcs</b> filler adjusted &nbsp;|&nbsp; '
             f'<b>{fails}</b> write failures &nbsp;|&nbsp; '
             f'Submitted: <b>{"YES" if submitted else "no"}</b></p>')

    errs = [(r.get('sku'), r.get('error')) for r in results if r.get('error')]
    if errs:
        H.append('<div class="err-banner"><h2>Attention</h2><ul>')
        for sku, e in errs:
            H.append(f'<li><b>{_esc(sku)}</b> — {_esc(e)}</li>')
        H.append('</ul></div>')

    for r in results:
        plan = r.get('plan') or {}
        H.append('<div class="product">')
        H.append(f'<div class="pname">{_esc(_pname(r))}</div>')
        if not plan:
            H.append(f'<p class="stfail">FAILED — {_esc(r.get("error") or "unknown error")}</p></div>')
            continue
        status = plan.get('status', '')
        sub = r.get('submitted')
        sub_txt = 'YES' if sub else ('n/a' if sub is None and not r.get('written') else 'no')
        H.append(f'<p class="meta">target={_esc(r.get("target_dow"))} {_esc(r.get("target_date"))} | '
                 f'TF={plan.get("tray_factor")} | column total={plan.get("total_fo")} pcs | '
                 f'shortfall=<b>{plan.get("shortfall")}</b> | action=<b>{_esc(plan.get("action", ""))}</b> | '
                 f'status=<b>{_esc(status.replace("_", " "))}</b> | '
                 f'written={r.get("written", 0)} | failed={r.get("failed", 0)} | '
                 f'submitted={sub_txt}</p>')
        if r.get('grand_total_fo') is not None and r.get('grand_total_fo') != r.get('summed_fo'):
            H.append(f'<p class="note">Grand Totals {r["grand_total_fo"]} vs summed rows {r["summed_fo"]}</p>')

        writes = {w['store_id']: w for w in plan.get('writes', [])}
        wres = {w.get('store_id'): w for w in (r.get('writes') or [])}
        rows = [x for x in plan.get('rows', [])
                if x.get('store_id') != '__unseen__'
                and (x['so'] or x['adj'] or x['fo'] or x['store_id'] in FILLER_STORES)]
        hidden = len([x for x in plan.get('rows', []) if x.get('store_id') != '__unseen__']) - len(rows)
        H.append('<table><tr><th>Store</th><th>S.O.</th><th>ADJ</th><th>F.O.</th>'
                 '<th>Filler</th><th>ADJ after</th><th>Status</th></tr>')
        for x in rows:
            sid = x['store_id']
            w = writes.get(sid)
            name = _esc(f"{x.get('store_name') or sid}")
            cls = 'burger_joint' if 'Burger Joint' in name else ''
            if w:
                res = wres.get(sid)
                if r.get('dry_run'):
                    st, scls = 'planned (dry run)', 'hold'
                elif res is None:
                    st, scls = 'planned', 'hold'
                elif res.get('success'):
                    st = 'submitted &#10003;' if sub else 'written &#10003;'
                    scls = 'stok'
                else:
                    st, scls = f"FAILED ({_esc(res.get('error', ''))})", 'stfail'
                dcls = 'order' if w['delta'] > 0 else 'remove'
                H.append(f'<tr><td class="{cls}">{name}</td><td>{x["so"]}</td><td>{x["adj"]}</td>'
                         f'<td>{x["fo"]}</td><td class="{dcls}">{w["delta"]:+d}</td>'
                         f'<td><b>{w["new_adj"]}</b></td><td class="{scls}">{st}</td></tr>')
            else:
                lock = '' if x.get('adjustable') else ' (locked)'
                H.append(f'<tr><td class="{cls}">{name}</td><td>{x["so"]}</td><td>{x["adj"]}</td>'
                         f'<td>{x["fo"]}</td><td class="hold">&ndash;</td><td class="hold">{x["adj"]}</td>'
                         f'<td class="hold">read only{lock}</td></tr>')
        H.append('</table>')
        if hidden:
            H.append(f'<p class="meta">{hidden} other route customers at 0 not shown.</p>')
        for n in plan.get('notes', []):
            H.append(f'<p class="note">note: {_esc(n)}</p>')
        H.append('</div>')

    H.append('<div class="footer">Automated message from the Levaintron tray balancer '
             '(route 7001 Customers grid). One column per run: the nearest adjustable delivery date.'
             '</div></body></html>')
    return "".join(H)
