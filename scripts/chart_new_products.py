"""
Generate daily expected sales charts for new products (500112 & 500113)
using seasonal_pattern data from build_forecast_from_sales.

Same layout as chart_old_multipliers.py: 3x4 monthly subplots with
weekday/weekend coloring, base line, monthly flat line, WOM boundaries.
"""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
from datetime import date
import calendar

YEAR = 2026

PRODUCTS = {
    '500112': {
        'name': 'Mock up Tortilla Original 10IN 10PK',
        'base': 7.55,
        'monthly': {
            1: 1.15, 2: 1.02, 3: 0.99, 4: 1.00,
            5: 0.95, 6: 0.76, 7: 1.17, 8: 1.00,
            9: 0.92, 10: 1.03, 11: 1.06, 12: 1.10
        },
        'dow': {
            0: 0.98, 1: 1.13, 2: 0.85, 3: 0.96,
            4: 1.04, 5: 0.98, 6: 1.05
        },
        'wom': {
            1:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # Jan [FLAT]
            2:  {1: 1.02, 2: 0.96, 3: 0.97, 4: 1.08},  # Feb [DATA]
            3:  {1: 1.24, 2: 0.85, 3: 0.94, 4: 0.97},  # Mar [DATA]
            4:  {1: 1.12, 2: 0.93, 3: 0.97, 4: 0.98},  # Apr [INTERP]
            5:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # May [FLAT]
            6:  {1: 0.65, 2: 1.10, 3: 1.01, 4: 1.25},  # Jun [DATA]
            7:  {1: 0.77, 2: 0.98, 3: 1.33, 4: 1.00},  # Jul [DATA]
            8:  {1: 1.21, 2: 0.93, 3: 0.78, 4: 1.19},  # Aug [DATA]
            9:  {1: 0.80, 2: 1.00, 3: 1.03, 4: 1.15},  # Sep [DATA]
            10: {1: 1.15, 2: 1.00, 3: 1.00, 4: 0.74},  # Oct [DATA]
            11: {1: 0.90, 2: 1.11, 3: 0.88, 4: 1.00},  # Nov [DATA]
            12: {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # Dec [FLAT]
        },
    },
    '500113': {
        'name': 'Mock up English Muffin Extra Crisp 6PK',
        'base': 5.25,
        'monthly': {
            1: 0.70, 2: 0.62, 3: 0.78, 4: 1.00,
            5: 1.28, 6: 0.97, 7: 1.29, 8: 1.35,
            9: 1.17, 10: 0.87, 11: 0.86, 12: 0.60
        },
        'dow': {
            0: 0.96, 1: 1.15, 2: 0.89, 3: 0.97,
            4: 1.00, 5: 0.97, 6: 1.05
        },
        'wom': {
            1:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # Jan [FLAT]
            2:  {1: 1.10, 2: 0.93, 3: 0.93, 4: 1.03},  # Feb [DATA]
            3:  {1: 0.85, 2: 0.65, 3: 1.01, 4: 1.40},  # Mar [DATA]
            4:  {1: 0.93, 2: 0.82, 3: 1.00, 4: 1.20},  # Apr [INTERP]
            5:  {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # May [FLAT]
            6:  {1: 1.00, 2: 1.18, 3: 0.94, 4: 0.87},  # Jun [DATA]
            7:  {1: 0.93, 2: 1.11, 3: 0.97, 4: 1.00},  # Jul [DATA]
            8:  {1: 0.93, 2: 0.95, 3: 1.07, 4: 1.13},  # Aug [DATA]
            9:  {1: 1.19, 2: 1.00, 3: 1.00, 4: 0.83},  # Sep [DATA]
            10: {1: 0.94, 2: 0.96, 3: 1.00, 4: 1.15},  # Oct [DATA]
            11: {1: 1.29, 2: 0.83, 3: 0.89, 4: 1.00},  # Nov [DATA]
            12: {1: 1.00, 2: 1.00, 3: 1.00, 4: 1.00},  # Dec [FLAT]
        },
    },
}


def get_week_of_month(day: int) -> int:
    if day <= 7: return 1
    elif day <= 14: return 2
    elif day <= 21: return 3
    else: return 4


def generate_monthly_chart(sku, product):
    name = product['name']
    base = product['base']
    monthly = product['monthly']
    dow = product['dow']
    wom = product['wom']

    fig, axes = plt.subplots(3, 4, figsize=(20, 12))
    fig.suptitle(f'SKU {sku} — {name}\nDaily Expected Sales by Month',
                 fontsize=16, fontweight='bold', y=0.98)

    for m in range(1, 13):
        ax = axes[(m-1)//4][(m-1)%4]

        days_in_month = calendar.monthrange(YEAR, m)[1]
        month_days = list(range(1, days_in_month + 1))

        month_sales = []
        bar_colors = []
        for day in month_days:
            d = date(YEAR, m, day)
            m_mult = monthly[m]
            d_mult = dow[d.weekday()]
            w = get_week_of_month(day)
            w_mult = wom[m][w]

            sales = base * m_mult * d_mult * w_mult
            month_sales.append(sales)

            if d.weekday() >= 5:
                bar_colors.append('#FF9800')  # weekend
            else:
                bar_colors.append('#2196F3')  # weekday

        month_sales = np.array(month_sales)

        # Bar chart
        ax.bar(month_days, month_sales, color=bar_colors, alpha=0.7, width=0.8)

        # WOM boundaries
        for wk_boundary in [7.5, 14.5, 21.5]:
            ax.axvline(x=wk_boundary, color='green', linestyle=':', alpha=0.4, linewidth=1)

        # Base sales line
        ax.axhline(y=base, color='red', linestyle='--', alpha=0.5, linewidth=1)

        # Monthly flat line
        flat_monthly = base * monthly[m]
        ax.axhline(y=flat_monthly, color='purple', linestyle='-', alpha=0.4, linewidth=1.5)

        ax.set_xlim(0.5, 31.5)
        ax.set_ylim(0, max(month_sales) * 1.3 + 0.5)
        ax.tick_params(labelsize=8)

        # WOM labels (after ylim is set)
        for wk in range(1, 5):
            wom_val = wom[m][wk]
            x_pos = (wk - 1) * 7 + 4
            if x_pos <= days_in_month:
                ax.text(x_pos, ax.get_ylim()[1] * 0.95,
                        f'W{wk}:{wom_val:.2f}', ha='center', fontsize=7, color='green')

        avg_sales = np.mean(month_sales)
        ax.set_title(f'{calendar.month_abbr[m]} (M:{monthly[m]:.2f}, avg:{avg_sales:.1f}/day)',
                     fontsize=10, fontweight='bold')

        if (m-1)//4 == 2:
            ax.set_xlabel('Day of Month', fontsize=8)
        if (m-1)%4 == 0:
            ax.set_ylabel('Expected Sales', fontsize=8)

    # Legend
    legend_elements = [
        mpatches.Patch(facecolor='#2196F3', alpha=0.7, label='Weekday'),
        mpatches.Patch(facecolor='#FF9800', alpha=0.7, label='Weekend'),
        plt.Line2D([0], [0], color='red', linestyle='--', label=f'Base ({base})'),
        plt.Line2D([0], [0], color='purple', linestyle='-', alpha=0.4, linewidth=1.5, label='Monthly flat'),
        plt.Line2D([0], [0], color='green', linestyle=':', label='WOM boundary'),
    ]
    fig.legend(handles=legend_elements, loc='lower center', ncol=5, fontsize=10,
               bbox_to_anchor=(0.5, 0.01))

    plt.tight_layout(rect=[0, 0.04, 1, 0.96])
    out_path = f'charts/seasonal_monthly_{sku}.png'
    plt.savefig(out_path, dpi=150, bbox_inches='tight')
    plt.close()
    print(f"Saved: {out_path}")


for sku, product in PRODUCTS.items():
    generate_monthly_chart(sku, product)
    print(f"  {sku} base={product['base']}, "
          f"highest month: {calendar.month_abbr[max(product['monthly'], key=product['monthly'].get)]} "
          f"({max(product['monthly'].values()):.2f}), "
          f"lowest month: {calendar.month_abbr[min(product['monthly'], key=product['monthly'].get)]} "
          f"({min(product['monthly'].values()):.2f})")
