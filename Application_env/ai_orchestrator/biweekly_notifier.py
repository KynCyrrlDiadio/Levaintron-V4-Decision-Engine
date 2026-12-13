#!/usr/bin/env python3
"""Email summary for a Biweekly Manager run (v1 Products view or v2 Customers
grid) — and for the TriWeek Manager, which passes result['title'],
result['week_label'] and a per-cell 'product_name'. Reuses pipeline_notifier.send_email (SMTP creds from /etc/levaintron/env).

Reports every order cell the run touched, grouped by product, and raises a red
banner for any HUB write failure, submit failure, aborted run or crash.
Best-effort: nothing in here may raise into the daemon.
"""

import html
import logging
from datetime import datetime, date

try:
    from .pipeline_notifier import send_email
    from .biweekly_manager import BIWEEKLY_PRODUCTS, STORE_NAMES, STORE_ORDER
except ImportError:
    from pipeline_notifier import send_email
    from biweekly_manager import BIWEEKLY_PRODUCTS, STORE_NAMES, STORE_ORDER

logger = logging.getLogger(__name__)

_DOW = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']


# ── Normalisation (v1 and v2 result dicts differ per cell) ────────────────────

def _cfg_qty(pid: str, store_id: str, date_str: str):
    """Configured quantity for a cell, for v1 failure rows that carry no qty."""
    cfg = BIWEEKLY_PRODUCTS.get(pid) or {}
    if 'delivery_groups' not in cfg:
        return cfg.get('store_quantities', {}).get(store_id)
    dow = None
    try:
        dow = date.fromisoformat(date_str).weekday()
    except Exception:
        pass
    hits = [g['store_quantities'][store_id] for g in cfg['delivery_groups'].values()
            if store_id in g['store_quantities'] and (dow is None or g['day_of_week'] == dow)]
    return hits[0] if len(hits) == 1 else None


def _rows(result: dict) -> list:
    """Flatten result['results'] into uniform per-cell rows."""
    all_submitted = (not result.get('submits_failed') and not result.get('aborted')
                     and (result.get('submits_ok') or 0) > 0)
    rows = []
    for key, v in (result.get('results') or {}).items():
        parts = str(key).split('_')
        store_id = str(v.get('store_id') or parts[0])
        pid = str(v.get('product') or (parts[1] if len(parts) > 1 else '?'))
        d = str(v.get('date') or (parts[2] if len(parts) > 2 else ''))
        qty = v.get('qty')
        if qty is None:
            qty = _cfg_qty(pid, store_id, d)
        was = v.get('previous_adj', v.get('current_adj'))
        if not v.get('success'):
            kind, status = 'failed', f"FAILED — {v.get('error') or 'unknown error'}"
        elif v.get('unchanged'):
            kind, status = 'unchanged', 'already in place'
        elif v.get('dry_run'):
            kind, status = 'dry', 'planned (dry run)'
        elif all_submitted and v.get('verified') is False:
            kind, status = 'unverified', f"submitted / NOT VERIFIED (grid shows {v.get('grid_adj')})"
        elif all_submitted:
            kind, status = 'written', ('submitted ✓ (repaired)' if v.get('repaired') else 'submitted ✓')
        else:
            kind, status = 'unsubmitted', 'written — SUBMIT NOT CONFIRMED'
        try:
            dow = _DOW[date.fromisoformat(d).weekday()]
        except Exception:
            dow = ''
        rows.append({
            'store_id': store_id, 'pid': pid, 'date': d, 'dow': dow, 'qty': qty, 'was': was,
            'store': v.get('store_name') or v.get('store') or STORE_NAMES.get(store_id, store_id),
            'kind': kind, 'status': status, 'error': v.get('error'),
            'name': v.get('product_name') or (BIWEEKLY_PRODUCTS.get(pid) or {}).get('name', ''),
        })
    prod_order = {p: i for i, p in enumerate(BIWEEKLY_PRODUCTS)}
    store_order = {s: i for i, s in enumerate(STORE_ORDER)}
    rows.sort(key=lambda r: (prod_order.get(r['pid'], 999), r['pid'], r['date'],
                             store_order.get(r['store_id'], 999)))
    return rows


def _pcs(rows, *kinds) -> int:
    return sum(int(r['qty'] or 0) for r in rows if r['kind'] in kinds)


def _incidents(result: dict, rows: list) -> list:
    """Human-readable list of everything that needs attention."""
    out = []
    if result.get('error'):
        out.append(f"Run error: {result['error']}")
    if result.get('aborted'):
        out.append("Run ABORTED before finishing — remaining products were not ordered.")
    for s in result.get('submit_log') or []:                      # v2
        if not s.get('success'):
            out.append(f"Submit failed [{s.get('label')}]: {s.get('error')} "
                       f"({s.get('orders', 0)} orders in popup, {s.get('attempts', 0)} attempt(s))")
    for sid, s in (result.get('submit_results') or {}).items():   # v1
        if isinstance(s, dict) and not s.get('success'):
            out.append(f"Submit failed [{STORE_NAMES.get(sid, sid)}]: {s.get('error')}")
    for r in rows:
        if r['kind'] == 'unverified':
            out.append(f"NOT VERIFIED on read-back: {r['pid']} {r['name']} @ {r['store']} "
                       f"{r['dow']} {r['date']} qty {r['qty'] if r['qty'] is not None else '?'} — {r['status']}")
    for r in rows:
        if r['kind'] == 'failed':
            out.append(f"Write failed: {r['pid']} {r['name']} @ {r['store']} "
                       f"{r['dow']} {r['date']} qty {r['qty'] if r['qty'] is not None else '?'} — {r['error']}")
    return out


def _title(result: dict) -> str:
    return result.get('title') or 'Biweekly'


def _week_label(result: dict) -> str:
    if result.get('week_label'):
        return result['week_label']
    wk = result.get('iso_week')
    return f"wk {wk} ({'EVEN' if result.get('order_week') else 'ODD'})"


# ── Plain text ────────────────────────────────────────────────────────────────

def format_text(result: dict, mode: str, nav: str) -> str:
    rows = _rows(result)
    inc = _incidents(result, rows)
    L = [f"Levaintron {_title(result)} Manager — {mode.upper()} ({nav})",
         f"Generated: {datetime.now():%Y-%m-%d %H:%M:%S}",
         f"Target week: ISO {_week_label(result)[3:]}, Monday {result.get('target_monday')}",
         f"Written: {result.get('written', 0)} cells / {_pcs(rows, 'written', 'unsubmitted', 'dry')} pcs   "
         f"Already in place: {result.get('unchanged', 0)} cells / {_pcs(rows, 'unchanged')} pcs   "
         f"Failed: {result.get('failed', 0)}   "
         f"Submits ok/failed: {result.get('submits_ok', 0)}/{result.get('submits_failed', 0)}", ""]
    if inc:
        L.append("!! ATTENTION — INCIDENTS !!")
        L += [f"  - {i}" for i in inc]
        L.append("")
    for note in result.get('notices') or []:
        L.append(f"NOTE: {note}")
    if not rows and not inc:
        L.append("Nothing to order this week (maintenance only).")
    cur = None
    for r in rows:
        if r['pid'] != cur:
            cur = r['pid']
            L.append(f"\n{r['name']} ({cur})")
        q = r['qty'] if r['qty'] is not None else '?'
        L.append(f"  {r['date']} {r['dow']:<3} {r['store'][:30]:<30} qty {q:>3}  {r['status']}")
    return "\n".join(L)


# ── HTML (same stylesheet as pipeline_notifier / tray_balancer_notifier) ─────

_CSS = """<html><head><style>
        body { font-family: Arial, sans-serif; margin: 20px; color:#222; }
        h1 { color:#333; border-bottom:2px solid #6f4e37; padding-bottom:8px; }
        .meta { color:#555; font-size:13px; }
        .product { background:#f8f9fa; padding:12px 15px; margin:12px 0;
                   border-radius:5px; border-left:4px solid #6f4e37; }
        .product.bad { border-left-color:#dc3545; }
        .pname { font-size:16px; font-weight:bold; }
        table { border-collapse:collapse; width:100%; margin:8px 0; font-size:13px; }
        th,td { border:1px solid #ddd; padding:5px 9px; text-align:left; }
        th { background:#6f4e37; color:#fff; }
        .order { color:#28a745; font-weight:bold; }
        .hold { color:#777; }
        .fail-banner { background:#f8d7da; border:2px solid #dc3545; padding:12px;
                       margin:14px 0; border-radius:5px; }
        .fail-banner h2 { color:#721c24; margin:0 0 6px 0; }
        .stfail { color:#dc3545; font-weight:bold; }
        .stwarn { color:#b36b00; font-weight:bold; }
        .stok { color:#28a745; }
        .footer { margin-top:24px; padding-top:10px; border-top:1px solid #ddd;
                  color:#666; font-size:12px; }
    </style></head><body>"""

_STATUS_CLS = {'failed': 'stfail', 'unverified': 'stfail', 'unsubmitted': 'stwarn', 'written': 'stok',
               'unchanged': 'hold', 'dry': 'hold'}


def _esc(x) -> str:
    return html.escape(str(x if x is not None else ''))


def format_html(result: dict, mode: str, nav: str) -> str:
    rows = _rows(result)
    inc = _incidents(result, rows)
    H = [_CSS, f"<h1>Levaintron {_esc(_title(result))} Manager</h1>"]
    H.append(f'<p class="meta"><b>Generated:</b> {datetime.now():%Y-%m-%d %H:%M:%S} &nbsp;|&nbsp; '
             f'<b>Mode:</b> {_esc(mode.upper())} ({_esc(nav)}) &nbsp;|&nbsp; '
             f'<b>Target week:</b> ISO {_esc(_week_label(result)[3:])}, Monday {_esc(result.get("target_monday"))}</p>')
    n_prod = len({r['pid'] for r in rows})
    n_bad = len({r['pid'] for r in rows if r['kind'] in ('failed', 'unsubmitted', 'unverified')})
    H.append(f'<p class="meta"><b>{n_prod - n_bad}/{n_prod}</b> products ok &nbsp;|&nbsp; '
             f'<b>{_pcs(rows, "written", "unsubmitted", "dry")} pcs</b> ordered '
             f'({result.get("written", 0)} cells) &nbsp;|&nbsp; '
             f'<b>{_pcs(rows, "unchanged")} pcs</b> already in place '
             f'({result.get("unchanged", 0)} cells) &nbsp;|&nbsp; '
             f'<b>{result.get("failed", 0)}</b> write failures &nbsp;|&nbsp; '
             f'Submits ok/failed: <b>{result.get("submits_ok", 0)}/{result.get("submits_failed", 0)}</b></p>')

    if inc:
        H.append(f'<div class="fail-banner"><h2>&#9888; {len(inc)} incident(s) — check HUB</h2><ul>')
        H += [f'<li>{_esc(i)}</li>' for i in inc]
        H.append('</ul></div>')
    for note in result.get('notices') or []:
        H.append(f'<p class="stwarn">Note: {_esc(note)}</p>')
    if not rows and not inc:
        H.append('<p>Nothing to order this week (maintenance only).</p>')

    by_pid = {}
    for r in rows:
        by_pid.setdefault(r['pid'], []).append(r)
    for pid, prs in by_pid.items():
        name = prs[0]['name']
        bad = any(r['kind'] in ('failed', 'unsubmitted', 'unverified') for r in prs)
        H.append(f'<div class="product{" bad" if bad else ""}">')
        H.append(f'<div class="pname">{_esc(name)} ({_esc(pid)})</div>')
        H.append(f'<p class="meta">ordered={_pcs(prs, "written", "unsubmitted", "dry")} pcs | '
                 f'in place={_pcs(prs, "unchanged")} pcs | '
                 f'failed={sum(1 for r in prs if r["kind"] == "failed")}</p>')
        H.append('<table><tr><th>Date</th><th>Store</th><th>Qty</th><th>Was</th><th>Status</th></tr>')
        for r in prs:
            q = r['qty'] if r['qty'] is not None else '?'
            qcls = 'order' if r['kind'] in ('written', 'dry', 'unsubmitted') else 'hold'
            H.append(f'<tr><td>{_esc(r["date"])} {_esc(r["dow"])}</td><td>{_esc(r["store"])}</td>'
                     f'<td class="{qcls}">{_esc(q)}</td>'
                     f'<td class="hold">{_esc(r["was"]) if r["was"] is not None else "&ndash;"}</td>'
                     f'<td class="{_STATUS_CLS[r["kind"]]}">{_esc(r["status"])}</td></tr>')
        H.append('</table></div>')

    H.append(f'<div class="footer">Automated message from the Levaintron {_esc(_title(result).lower())} manager '
             '(fixed-quantity roster, no MLP). Qty is the ADJ value written for that store and date.'
             '</div></body></html>')
    return "".join(H)


# ── Entry points ──────────────────────────────────────────────────────────────

def send_biweekly_summary(result: dict, mode: str = 'live', nav: str = 'products') -> bool:
    """Email the outcome of one biweekly run. Never raises."""
    try:
        result = result or {}
        rows = _rows(result)
        inc = _incidents(result, rows)
        attn = bool(inc) or (bool(rows) and not result.get('success', False))
        if rows:
            detail = (f"{_pcs(rows, 'written', 'unsubmitted', 'dry')} pcs ordered, "
                      f"{result.get('written', 0)} written, {result.get('unchanged', 0)} unchanged, "
                      f"{result.get('failed', 0)} FAILED")
            if result.get('submits_failed') or result.get('aborted'):
                detail += ", SUBMIT FAILED" if result.get('submits_failed') else ", ABORTED"
        else:
            detail = str(result.get('error') or 'nothing to order')[:90]
        subject = (f"[Levaintron] {_title(result)} {_week_label(result)} — {detail} "
                   f"[{'ATTN' if attn else 'OK'}/{mode}]")
        text = format_text(result, mode, nav)
        logger.info(f"{_title(result)} summary:\n" + text)
        try:
            html_body = format_html(result, mode, nav)
        except Exception as e:  # never let the pretty version block the plain one
            logger.warning(f"HTML summary failed ({e}); sending text only")
            html_body = None
        return send_email(subject, text, html_body)
    except Exception as e:
        logger.error(f"Biweekly summary email failed (non-fatal): {e}", exc_info=True)
        return False


def send_biweekly_crash(error: str, mode: str = 'live', nav: str = 'products',
                        title: str = 'Biweekly', unit: str = 'levaintron-biweekly') -> bool:
    """Email when the run produced no result at all (Chrome/HUB/exception). Never raises."""
    try:
        subject = f"[Levaintron] {title} run FAILED — {str(error)[:80]} [ATTN/{mode}]"
        text = (f"Levaintron {title} Manager — {mode.upper()} ({nav})\n"
                f"Generated: {datetime.now():%Y-%m-%d %H:%M:%S}\n\n"
                f"The run did not complete and returned no result:\n  {error}\n\n"
                f"Orders for this week may NOT have been placed. Check HUB and\n"
                f"  sudo journalctl -u {unit} --since today --no-pager")
        logger.info("Biweekly crash notice:\n" + text)
        return send_email(subject, text)
    except Exception as e:
        logger.error(f"Biweekly crash email failed (non-fatal): {e}", exc_info=True)
        return False
