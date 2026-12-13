"""Build an offline Customers-grid page: synthetic header + REAL Market Demo block
+ synthetic Burger Joint / GROCERY DEMO / Co-op / trap rows + Grand Totals + paginator stub."""
import sys, pathlib
FX = pathlib.Path(sys.argv[1])
market_demo = (FX / 'market_demo_block.html').read_text()

DATES = [('Oct-25','Sun',True),('Oct-26','Mon',False),('Oct-27','Tue',False),('Oct-28','Wed',False),
         ('Oct-29','Thu',False),('Oct-30','Fri',False),('Oct-31','Sat',False)]
DATES2 = [('Nov-1','Sun'),('Nov-2','Mon'),('Nov-3','Tue'),('Nov-4','Wed'),('Nov-5','Thu'),('Nov-6','Fri'),('Nov-7','Sat')]

def header():
    h = []
    for d, dow, cur in DATES:
        h.append(f'<div class="div-content day{" current" if cur else ""}">{d}<br>{dow}</div>')
    h.append('<div class="div-content day totals">Week 44<br>Totals</div>')
    for d, dow in DATES2:
        h.append(f'<div class="div-content day">{d}<br>{dow}</div>')
    h.append('<div class="div-content day totals">Week 45<br>Totals</div>')
    return '<div class="header-row">' + ''.join(h) + '</div>'

def cell_locked(kind, v):
    return f'<div class="cell {kind} unadjustable"><span>{v}</span></div>'
def cell_adj(kind, v):
    val = f' value="{v}"' if v not in (0, None) else ''
    return (f'<div class="cell {kind} adjustable"><hub-cell controlname="{kind}"><form onsubmit="return false">'
            f'<input inputmode="numeric" pattern="[0-9\\.\\-]*" apphubcell=""{val}></form></hub-cell></div>')
def daycol(so, adj, fo, adjustable, cur=False, sup=''):
    c = cell_adj if adjustable else cell_locked
    return (f'<div class="div-content day{" current" if cur else ""}"><div class="cell-col">'
            f'{c("so", so)}{c("adj", adj)}'
            f'<div class="cell fo"><span>{fo}</span><span class="tray-rounding green">{sup}</span></div>'
            f'<div class="cell predictive"><span>&nbsp;</span></div></div></div>')
def totals(so, adj, fo):
    return (f'<div class="div-content day totals"><div class="cell-col"><div class="cell so"><span>{so}</span></div>'
            f'<div class="cell adj"><span>{adj}</span></div><div class="cell fo"><span>{fo}</span></div></div></div>')

def block(sid, name, company, tf, week1, week2):
    """week1/week2: list of 7 tuples (so, adj, fo, adjustable)."""
    cols = ''.join(daycol(*w, cur=(i == 0)) for i, w in enumerate(week1))
    cols += totals(sum(w[0] for w in week1), sum(w[1] for w in week1), sum(w[2] for w in week1))
    cols += ''.join(daycol(*w) for w in week2)
    cols += totals(sum(w[0] for w in week2), sum(w[1] for w in week2), sum(w[2] for w in week2))
    return (f'<div class="item"><div class="row"><div class="div-content details">'
            f'<div class="col full-details"><div class="label"><span>Customer</span></div>'
            f'<div class="value"><span>{sid} {name}</span><p>{company}</p></div></div>'
            f'<div class="col wrr"><div class="label">4wk Rtn%</div><div class="value"><span class="wrr">0.0%</span></div>'
            f'<div class="tray_factor">TF {tf}</div></div>'
            f'<div class="col types"><span>S.O.</span><span>ADJ</span><span>F.O.</span><span>SFO</span></div>'
            f'</div>{cols}</div></div>')

L = lambda so, fo: (so, 0, fo, False)          # locked column
A = lambda so, adj, fo: (so, adj, fo, True)     # adjustable column
Z = (0, 0, 0, False)
ZA = (0, 0, 0, True)

# Week 44 (Sun..Sat): Sun,Mon,Tue,Wed locked; Thu,Fri,Sat adjustable.  Week 45 all adjustable (Sun locked-ish: keep adjustable 0)
burger_joint_demoville  = block('70012021', 'BURGER JOINT DEMO 21', 'DEMO FOOD SERVICES LTD', 24,
    [Z, L(12,12), Z, Z, A(0,0,0), A(12,0,12), ZA], [ZA, A(12,0,12), ZA, ZA, ZA, A(12,0,12), ZA])
burger_joint_blackf   = block('70012022', 'BURGER JOINT DEMO 22', 'DEMO FOOD SERVICES LTD', 24,
    [Z, (12,-12,0,False), Z, Z, A(24,0,24), ZA, ZA], [ZA, A(12,0,12), ZA, ZA, A(12,0,12), ZA, ZA])  # Thu 24 -> total 60 -> shortfall 12 (add path)
burger_joint_reddeer  = block('70012023', 'BURGER JOINT DEMO 23', 'DEMO RESTAURANTS INC', 24,
    [Z, L(4,4), L(4,4), Z, A(6,0,6), ZA, A(6,0,6)], [ZA, A(4,0,4), A(4,0,4), ZA, A(6,0,6), ZA, A(6,0,6)])
burger_joint_northfield   = block('70012024', 'BURGER JOINT DEMO 24', 'DEMO FOOD SERVICES LTD', 24,
    [Z, L(6,6), Z, Z, A(5,0,5), ZA, A(5,0,5)], [ZA, A(6,0,6), ZA, ZA, A(5,0,5), ZA, A(5,0,5)])
grocery_demo         = block('70012001', 'FICTIONAL GROCERY DEMO 1', 'MARKET DEMO INC', 24,
    [Z, L(0,2), L(0,20), Z, ZA, A(0,12,12), ZA], [ZA]*7)
pony        = block('70012031', 'FICTIONAL EXPRESS DEMO 31', 'DEMO HOLDINGS LTD', 24, [Z]*4 + [ZA]*3, [ZA]*7)
coop        = block('70012002', 'COOP', 'DEMO CO-OPERATIVES', 24, [Z]*4 + [ZA]*3, [ZA]*7)

# Grand totals Thu = 25 (Market Demo) + 0 + 24 + 6 + 5 + 0 + 0 = 60
gt_vals = [0, 24, 48, 0, 60, 24, 11]
gt2 = [0, 34, 28, 0, 23, 12, 11]
# Live DOM 2026-11-08: the Grand Totals row is div.row.subline.totals and its two
# week-total columns are plain .div-content.day (NO 'totals' class) — 16 day columns
# for 14 date headers. The scraper must align them by position, not by count.
grand = ('<div class="item grand"><div class="row subline totals"><div class="div-content details"><span>Grand Totals</span></div>'
         + ''.join(f'<div class="div-content day"><span>{v}</span></div>' for v in gt_vals)
         + f'<div class="div-content day"><span>{sum(gt_vals)}</span></div>'
         + ''.join(f'<div class="div-content day"><span>{v}</span></div>' for v in gt2)
         + f'<div class="div-content day"><span>{sum(gt2)}</span></div></div></div>')

page = f'''<!doctype html><html><head><meta charset="utf-8"><title>fixture</title>
<style>.div-content.day{{display:inline-block;width:60px;vertical-align:top}} .item{{border-top:1px solid #ccc}} .cell{{height:22px}} input{{width:40px}}</style></head><body>
<form onsubmit="return false" class="filter-form"><input type="text" formcontrolname="product" value="500201 - MOCK UP TORTILLAS ORIGINAL 7IN 10PK"></form>
{header()}
{market_demo}{burger_joint_demoville}{burger_joint_blackf}{burger_joint_reddeer}{burger_joint_northfield}{grocery_demo}{pony}{coop}{grand}
<div class="paginator"><span>Items per page</span> <mat-select role="combobox"><span>35</span></mat-select> <span>1 - 8 of 8</span></div>
</body></html>'''
(FX / 'customers_grid_fixture.html').write_text(page)
print('fixture page written', len(page), 'bytes')
