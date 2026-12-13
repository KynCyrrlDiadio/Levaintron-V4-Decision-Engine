#!/usr/bin/env python3
"""
Biweekly Manager — Mock up Slow-Moving Products

Manages bi-weekly delivery scheduling, FIFO token inventory, sales tracking,
and returns processing for three slow-moving Mock up products.

Ordering rule
-------------
  Even ISO week → ORDER week : write ADJ quantities to each store's Monday cell,
                               create delivery tokens after confirmed submit
  Odd  ISO week → SKIP week  : biweekly products do nothing, except
                               delivery groups flagged 'parity': 'odd' / 'any'
                               and products flagged 'weekly': True

  Per-product flags
    'weekly': True        → orders every week regardless of ISO parity
                            (capability available; no product currently uses it)
    'track_tokens': True  → keep a FIFO token ledger for this product (create/expire).
                            Default is TRACK_TOKENS_DEFAULT = False: since 2026-11-18
                            no biweekly product is token tracked.

  Per-delivery-group flag
    'parity': 'even'      → (default) fires on even-week runs only
    'parity': 'odd'       → fires on odd-week runs only (e.g. Dollar Demo
                            Mock up flavour that alternates with 500323)
    'parity': 'any'       → fires every run
    Token creation on a given run only counts the groups that fired.

Token lifecycle (identical to white/rye bread)
----------------------------------------------
  add_delivery_tokens()   → in_stock  (arrival date + shelf_life_days expiry)
  expire_tokens()         → sold      (token age ≥ product shelf_life_days)
  process_returns()       → returned  (FIFO, oldest in_stock first)

Returns are processed on Tuesday and Friday, same as all other products.

Products managed
----------------
  500301  MOCK UP SOURDOUGH RYE MG 550G         32 units/delivery (4+4+4+10+10) shelf=20d
          ↳ Thursday: Market Demo 4, Co-op 4, GROCERY DEMO 4, Demo NF 10, Demo NF 10
  500302  MOCK UP BREAD CRANBERRY PUMPKIN 454G   30 units/delivery (5+5+4+8+8) shelf=20d
          ↳ Thursday: Market Demo 5, Co-op 5, GROCERY DEMO 4, Demo NF 8, Demo NF 8
  500303  MOCK UP BREAD SAN FRANCISCO STYLE SDOU 550G   24 units/delivery (8+8+8)    shelf=20d
          ↳ Friday: Market Demo 8, Demo NF 8, Demo NF 8 — no token tracking
  500304  MOCK UP BREAD SOURDOUGH 600G      24 units/delivery (8+8/4+4)  shelf=20d
          ↳ Thursday: Market Demo 8, Co-op 8 | Friday: Demo NF 4, Demo NF 4 — no token tracking
  500305  MOCK UP BAGELS WHOLE WHEAT 6PK         12 units/delivery (4+4+4)    shelf=12d
  500306  MOCK UP BAGEL PROTEIN EVERYTHING 5PK  12 units/delivery (6+6)      shelf=12d  (Co-op + BK Value Foods Demo, Saturday)
  500307  MOCK UP SIG PULL APARTS WHITE 12PK      7 units/delivery (7)        shelf=16d  (added 2026-11-29)
          ↳ Thursday: Co-op 7 (one 7-tray) — Co-op only
  500308  MOCK UP SIG PULL APARTS SWEET HAW 12PK  7 units/delivery (7)        shelf=16d  (added 2026-11-29)
          ↳ Thursday: Co-op 7 (one 7-tray) — Co-op only
  500309  MOCK UP LOAF PROTEIN WHITE 600G        10 units/delivery (5+5)      shelf=16d  (added 2026-11-29)
          ↳ Saturday: Co-op 5, BK Value Foods Demo 5 (one 10-tray split)
  -- Tortillas (all below): Market Demo → Tuesday, GROCERY DEMO → Friday, Co-op → Saturday,
     Value Foods Demo → Saturday (500319); still even-week only.
     EXCEPTION 500321 (TF 24): all stores Monday 12 each + Thursday 6 each.
  500310  MOCK UP TORTILLA WW 10IN 10PK          36 units/delivery (12+12+12) shelf=30d
  500311  MOCK UP TORT BURRITO WHITE 12IN 6PK    30 units/delivery (10+10+10) shelf=30d
  500312  MOCK UP TORTILLA SUNDRD TOM 10IN 6PK   36 units/delivery (12+12+12) shelf=30d
  500313  MOCK UP TORT WH 5 5IN 10PK              54 units/delivery (18+18+18) shelf=30d
  500314  MOCK UP TORT YELLOW CORN 7IN 8PK        54 units/delivery (18+18+18) shelf=30d
  500315  MOCK UP TORTILLA CHEESE 10IN 6PK       36 units/delivery (12+12+12) shelf=30d
  500316  MOCK UP TORT ANCIENT GRAIN 10IN 8PK    36 units/delivery (12+12+12) shelf=30d
  500317  MOCK UP TORTILLAS SPINACH 10IN 6PK     36 units/delivery (12+12+12) shelf=30d
  500318  MOCK UP TORTILLA WHOLE WHEAT 7IN 10PK  54 units/delivery (18+18+18) shelf=30d
  500319  MOCK UP TORTILLA PROTEIN 8 5IN 6PK     48 units/delivery (12+12+12/12) shelf=30d
          ↳ Tue: Market Demo 12 | Fri: GROCERY DEMO 12 | Sat: Co-op 12, Value Foods Demo 12
  500320  MOCK UP TORTILLA WHITE 10IN 6PK         24 units/delivery (12+12)    shelf=30d  (GROCERY DEMO Fri, Co-op Sat)
  500321  MOCK UP TORTILLA KETO 7IN 6PK            72 units/week (Mon 4x12 + Thu 4x6) shelf=30d
          ↳ Monday: Market Demo, Co-op, GROCERY DEMO, Value Foods Demo (12 each) | Thursday: same stores (6 each)
  500323  MOCK UP HOT CHILI 260G I14                     140 units/delivery (10x14)     shelf=90d
          ↳ Tuesday:  GROCERY DEMO, Market Demo, Demo NF, Demo NF (14 each = 56)
          ↳ Saturday: Demo, Co-op, Wholesale Demo, Dollar Demo Demoville, Dollar Demo Northfield, GR Value Foods Demo (14 each = 84)
  500324  MOCK UP NACHO 260G I14             42 units/delivery (14+14+14)   shelf=90d  ODD WEEKS
          ↳ Saturday (odd ISO weeks only): Dollar Demo Demoville, Dollar Demo Northfield, GR Value Foods Demo Eastfield
  500325  MOCK UP STICKS CHEESE 90G I25           100 units/delivery (50+50)     shelf=90d  ODD WEEKS
          ↳ Saturday (odd ISO weeks only): Dollar Demo Demoville, Dollar Demo Northfield (2 trays each)
  500326  MOCK UP STICKS HOT CHILI 90G I25                 100 units/delivery (50+50)     shelf=90d  ODD WEEKS
          ↳ Saturday (odd ISO weeks only): Dollar Demo Demoville, Dollar Demo Northfield (2 trays each)
  500327  MOCK UP STICKS HOT CHILI 240G I12                 24 units/delivery (12+12)      shelf=90d
          ↳ Tuesday:  Demo NF, Demo NF (12 each) — same group as 500323

Stores (write order, HUB IDs)
-------------------------------
  70012004  FICTIONAL MARKET DEMO 4
  70012002  BK CO-OP 0214200463 DEMOVILLE
  70012001  FICTIONAL GROCERY DEMO 1
  70012003   BK VALUE FOODS DEMO 6646 EASTFIELD
  70012005  FICTIONAL PROVISIONS DEMO 5
  70012006  FICTIONAL PROVISIONS DEMO 6
  70012007  FICTIONAL CORNER DEMO 7
  70012008  FICTIONAL WHOLESALE DEMO 8
  70012009  FICTIONAL DOLLAR DEMO 9
  70012010  FICTIONAL DOLLAR DEMO 10
  70012011   FICTIONAL VALUE FOODS DEMO 11 (grocery side; 70012003 is the BK side)
"""

import logging
import time
from datetime import datetime, timedelta

logger = logging.getLogger('levaintron-biweekly')

# ─── Configuration ─────────────────────────────────────────────────────────────

STORE_ID = '70012004'                  # internal store identifier for token tables
BIWEEKLY_SHELF_LIFE_DAYS = 20      # shelf life for all three Mock up products

ORDER_WEEK_PARITY = 0              # 0 = even ISO weeks are ORDER weeks
SUBMIT_SETTLE_SECONDS = 15         # HUB refreshes/reloads the grid after a submit
SUBMIT_MAX_ATTEMPTS = 3            # Bread Store Demo dialog Submit click is dropped sometimes
# Token ledger for biweekly products is OFF (user decision 2026-11-18). Set a
# product's 'track_tokens': True, or flip this default, to turn it back on.
TRACK_TOKENS_DEFAULT = False

BIWEEKLY_PRODUCTS = {
    '500301': {
        'name': 'MOCK UP SOURDOUGH RYE MG 550G',
        'lead_time_days': 3,
        'shelf_life_days': 20,
        'total_units': 32,          # sum of all store quantities (four 8-trays)
        # Thursday delivery (even weeks); Value Foods Demo dropped this product
        'delivery_groups': {
            'thursday': {
                'day_of_week': 3,   # Thursday
                'store_quantities': {
                    '70012004': 4,   # Market Demo
                    '70012002': 4,   # Co-op
                    '70012001': 4,   # GROCERY DEMO
                    '70012005': 10,  # Demo Provisions Demo
                    '70012006': 10,  # Demo Provisions Demo
                },
            },
        },
    },
    '500302': {
        'name': 'MOCK UP BREAD CRANBERRY PUMPKIN 454G',
        'lead_time_days': 3,
        'shelf_life_days': 20,
        'total_units': 30,
        # Thursday delivery (even weeks), two 15-trays, Provisions Demo weighted
        'delivery_groups': {
            'thursday': {
                'day_of_week': 3,   # Thursday
                'store_quantities': {
                    '70012004': 5,   # Market Demo
                    '70012002': 5,   # Co-op
                    '70012001': 4,   # GROCERY DEMO
                    '70012005': 8,   # Demo Provisions Demo
                    '70012006': 8,   # Demo Provisions Demo
                },
            },
        },
    },
    '500303': {
        'name': 'MOCK UP BREAD SAN FRANCISCO STYLE SDOU 550G',
        'lead_time_days': 3,
        'shelf_life_days': 20,
        'total_units': 24,          # three 8-trays
        'track_tokens': False,      # slow mover — no FIFO token ledger
        'delivery_groups': {
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012004': 8,   # Market Demo
                    '70012005': 8,   # Demo Provisions Demo
                    '70012006': 8,   # Demo Provisions Demo
                },
            },
        },
    },
    '500304': {
        'name': 'MOCK UP BREAD SOURDOUGH 600G',
        'lead_time_days': 7,        # Mock up long-lead (same as Rye 500107)
        'shelf_life_days': 20,
        'total_units': 24,          # three 8-trays: Market Demo 8, Co-op 8, Provisions Demo 4+4
        'track_tokens': False,      # slow mover — no FIFO token ledger
        'delivery_groups': {
            'thursday': {
                'day_of_week': 3,   # Thursday
                'store_quantities': {
                    '70012004': 8,   # Market Demo
                    '70012002': 8,   # Co-op
                },
            },
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012005': 4,   # Demo Provisions Demo
                    '70012006': 4,   # Demo Provisions Demo
                },
            },
        },
    },
    '500305': {
        'name': 'MOCK UP BAGELS WHOLE WHEAT 6PK',
        'lead_time_days': 3,
        'shelf_life_days': 16,
        'total_units': 12,
        'store_quantities': {
            '70012002': 4,
            '70012001': 4,
            '70012003':  4,
        },
    },
    '500306': {
        'name': 'MOCK UP BAGEL PROTEIN EVERYTHING 5PK',
        'lead_time_days': 3,
        'shelf_life_days': 12,
        'total_units': 12,          # one 12-tray split 6/6
        'delivery_groups': {
            'saturday': {
                'day_of_week': 5,   # Saturday
                'store_quantities': {
                    '70012002': 6,    # Co-op
                    '70012003':  6,    # BK Value Foods Demo Eastfield
                },
            },
        },
    },
    '500307': {
        'name': 'MOCK UP SIG PULL APARTS WHITE 12PK',
        'lead_time_days': 3,
        'shelf_life_days': 16,
        'total_units': 7,           # one 7-tray (TF 7), Co-op only
        'delivery_groups': {
            'thursday': {
                'day_of_week': 3,   # Thursday (even weeks)
                'store_quantities': {
                    '70012002': 7,    # Co-op
                },
            },
        },
    },
    '500308': {
        'name': 'MOCK UP SIG PULL APARTS SWEET HAW 12PK',
        'lead_time_days': 3,
        'shelf_life_days': 16,
        'total_units': 7,           # one 7-tray (TF 7), Co-op only
        'delivery_groups': {
            'thursday': {
                'day_of_week': 3,   # Thursday (even weeks)
                'store_quantities': {
                    '70012002': 7,    # Co-op
                },
            },
        },
    },
    '500309': {
        'name': 'MOCK UP LOAF PROTEIN WHITE 600G',
        'lead_time_days': 3,
        'shelf_life_days': 16,
        'total_units': 10,          # one 10-tray (TF 10) split 5/5
        'delivery_groups': {
            'saturday': {
                'day_of_week': 5,   # Saturday (even weeks)
                'store_quantities': {
                    '70012002': 5,    # Co-op
                    '70012003':  5,    # BK Value Foods Demo Eastfield
                },
            },
        },
    },
    '500310': {
        'name': 'MOCK UP TORTILLA WW 10IN 10PK',
        'lead_time_days': 3,
        'shelf_life_days': 30,
        'total_units': 36,
        'delivery_groups': {
            'tuesday': {
                'day_of_week': 1,   # Tuesday
                'store_quantities': {
                    '70012004': 12,    # Market Demo
                },
            },
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012001': 12,    # GROCERY DEMO
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'store_quantities': {
                    '70012002': 12,    # Co-op
                },
            },
        },
    },
    '500311': {
        'name': 'MOCK UP TORT BURRITO WHITE 12IN 6PK',
        'lead_time_days': 3,
        'shelf_life_days': 30,
        'total_units': 30,
        'delivery_groups': {
            'tuesday': {
                'day_of_week': 1,   # Tuesday
                'store_quantities': {
                    '70012004': 10,    # Market Demo
                },
            },
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012001': 10,    # GROCERY DEMO
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'store_quantities': {
                    '70012002': 10,    # Co-op
                },
            },
        },
    },
    '500312': {
        'name': 'MOCK UP TORTILLA SUNDRD TOM 10IN 6PK',
        'lead_time_days': 3,
        'shelf_life_days': 30,
        'total_units': 36,
        'delivery_groups': {
            'tuesday': {
                'day_of_week': 1,   # Tuesday
                'store_quantities': {
                    '70012004': 12,    # Market Demo
                },
            },
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012001': 12,    # GROCERY DEMO
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'store_quantities': {
                    '70012002': 12,    # Co-op
                },
            },
        },
    },
    '500313': {
        'name': 'MOCK UP TORT WH 5 5IN 10PK',
        'lead_time_days': 3,
        'shelf_life_days': 30,
        'total_units': 54,
        'delivery_groups': {
            'tuesday': {
                'day_of_week': 1,   # Tuesday
                'store_quantities': {
                    '70012004': 18,    # Market Demo
                },
            },
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012001': 18,    # GROCERY DEMO
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'store_quantities': {
                    '70012002': 18,    # Co-op
                },
            },
        },
    },
    '500314': {
        'name': 'MOCK UP TORT YELLOW CORN 7IN 8PK',
        'lead_time_days': 3,
        'shelf_life_days': 30,
        'total_units': 54,
        'delivery_groups': {
            'tuesday': {
                'day_of_week': 1,   # Tuesday
                'store_quantities': {
                    '70012004': 18,    # Market Demo
                },
            },
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012001': 18,    # GROCERY DEMO
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'store_quantities': {
                    '70012002': 18,    # Co-op
                },
            },
        },
    },
    '500315': {
        'name': 'MOCK UP TORTILLA CHEESE 10IN 6PK',
        'lead_time_days': 3,
        'shelf_life_days': 30,
        'total_units': 36,
        'delivery_groups': {
            'tuesday': {
                'day_of_week': 1,   # Tuesday
                'store_quantities': {
                    '70012004': 12,    # Market Demo
                },
            },
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012001': 12,    # GROCERY DEMO
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'store_quantities': {
                    '70012002': 12,    # Co-op
                },
            },
        },
    },
    '500316': {
        'name': 'MOCK UP TORT ANCIENT GRAIN 10IN 8PK',
        'lead_time_days': 3,
        'shelf_life_days': 30,
        'total_units': 36,
        'delivery_groups': {
            'tuesday': {
                'day_of_week': 1,   # Tuesday
                'store_quantities': {
                    '70012004': 12,    # Market Demo
                },
            },
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012001': 12,    # GROCERY DEMO
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'store_quantities': {
                    '70012002': 12,    # Co-op
                },
            },
        },
    },
    '500317': {
        'name': 'MOCK UP TORTILLAS SPINACH 10IN 6PK',
        'lead_time_days': 3,
        'shelf_life_days': 30,
        'total_units': 36,
        'delivery_groups': {
            'tuesday': {
                'day_of_week': 1,   # Tuesday
                'store_quantities': {
                    '70012004': 12,    # Market Demo
                },
            },
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012001': 12,    # GROCERY DEMO
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'store_quantities': {
                    '70012002': 12,    # Co-op
                },
            },
        },
    },
    '500318': {
        'name': 'MOCK UP TORTILLA WHOLE WHEAT 7IN 10PK',
        'lead_time_days': 3,
        'shelf_life_days': 30,
        'total_units': 54,
        'delivery_groups': {
            'tuesday': {
                'day_of_week': 1,   # Tuesday
                'store_quantities': {
                    '70012004': 18,    # Market Demo
                },
            },
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012001': 18,    # GROCERY DEMO
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'store_quantities': {
                    '70012002': 18,    # Co-op
                },
            },
        },
    },
    '500319': {
        'name': 'MOCK UP TORTILLA PROTEIN 8 5IN 6PK',
        'lead_time_days': 3,
        'shelf_life_days': 30,
        'total_units': 48,          # four 12-trays
        'delivery_groups': {
            'tuesday': {
                'day_of_week': 1,   # Tuesday
                'store_quantities': {
                    '70012004': 12,   # Market Demo
                },
            },
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012001': 12,   # GROCERY DEMO
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'store_quantities': {
                    '70012002': 12,   # Co-op
                    '70012003': 12,    # Value Foods Demo Eastfield
                },
            },
        },
    },
    '500320': {
        'name': 'MOCK UP TORTILLA WHITE 10IN 6PK',
        'lead_time_days': 3,
        'shelf_life_days': 30,
        'total_units': 24,          # two 12-trays, GROCERY DEMO + Co-op only
        'delivery_groups': {
            'friday': {
                'day_of_week': 4,   # Friday
                'store_quantities': {
                    '70012001': 12,   # GROCERY DEMO
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday
                'store_quantities': {
                    '70012002': 12,   # Co-op
                },
            },
        },
    },
    '500321': {
        'name': 'MOCK UP TORTILLA KETO 7IN 6PK',
        'lead_time_days': 3,
        'shelf_life_days': 30,
        'total_units': 72,          # three 24-trays: Mon 2 trays (12/store) + Thu 1 tray (6/store)
        # EXCEPTION to the tortilla day mapping: tray factor 24, so all four
        # stores land the same day and share trays. Two deliveries per order
        # week — each store appears in BOTH groups.
        'delivery_groups': {
            'monday': {
                'day_of_week': 0,   # Monday
                'store_quantities': {
                    '70012004': 12,   # Market Demo
                    '70012002': 12,   # Co-op
                    '70012001': 12,   # GROCERY DEMO
                    '70012003':  12,   # Value Foods Demo Eastfield
                },
            },
            'thursday': {
                'day_of_week': 3,   # Thursday
                'store_quantities': {
                    '70012004': 6,    # Market Demo
                    '70012002': 6,    # Co-op
                    '70012001': 6,    # GROCERY DEMO
                    '70012003':  6,    # Value Foods Demo Eastfield
                },
            },
        },
    },
    '500322': {
        'name': 'MOCK UP BAGEL WHOLE WHEAT 6PK',
        'lead_time_days': 3,
        'shelf_life_days': 16,
        'total_units': 12,
        'store_quantities': {
            '70012004': 4,
            '70012002': 4,
            '70012001': 4,
        },
    },
    '500323': {
        'name': 'MOCK UP HOT CHILI 260G I14',
        'lead_time_days': 3,
        'shelf_life_days': 90,
        'total_units': 140,         # 10 stores x 14
        # Multi-day delivery: different stores on different days
        'delivery_groups': {
            'tuesday': {
                'day_of_week': 1,   # Monday=0, Tuesday=1
                'store_quantities': {
                    '70012001': 14,   # GROCERY DEMO
                    '70012004': 14,   # Market Demo
                    '70012005': 14,   # Demo Provisions Demo
                    '70012006': 14,   # Demo Provisions Demo
                },
            },
            'saturday': {
                'day_of_week': 5,   # Saturday=5
                'store_quantities': {
                    '70012007': 14,   # Demo
                    '70012002': 14,   # Co-op
                    '70012008': 14,   # Wholesale Demo Central City
                    '70012009': 14,   # FS Dollar Demo Demoville
                    '70012010': 14,   # FS Dollar Demo Northfield
                    '70012011':  14,   # GR Value Foods Demo Eastfield
                },
            },
        },
    },
    '500324': {
        'name': 'MOCK UP NACHO 260G I14',
        'lead_time_days': 3,
        'shelf_life_days': 90,
        'total_units': 42,          # three cases
        # ODD-week Saturday — alternates with 500323 Hot Chili (even Saturdays)
        # at the Dollar Demo and GR Value Foods Demo (all three get both flavours).
        'delivery_groups': {
            'saturday': {
                'day_of_week': 5,   # Saturday
                'parity': 'odd',
                'store_quantities': {
                    '70012009': 14,   # FS Dollar Demo Demoville
                    '70012010': 14,   # FS Dollar Demo Northfield
                    '70012011':  14,   # GR Value Foods Demo Eastfield
                },
            },
        },
    },
    '500325': {
        'name': 'MOCK UP STICKS CHEESE 90G I25',
        'lead_time_days': 3,
        'shelf_life_days': 90,
        'total_units': 100,         # two 25-trays per store, Dollar Demo only
        # ODD-week Saturday, rides with 500324 Nacho at the Dollar Demo
        'delivery_groups': {
            'saturday': {
                'day_of_week': 5,   # Saturday
                'parity': 'odd',
                'store_quantities': {
                    '70012009': 50,   # FS Dollar Demo Demoville
                    '70012010': 50,   # FS Dollar Demo Northfield
                },
            },
        },
    },
    '500326': {
        'name': 'MOCK UP STICKS HOT CHILI 90G I25',
        'lead_time_days': 3,
        'shelf_life_days': 90,
        'total_units': 100,         # two 25-trays per store, Dollar Demo only
        # ODD-week Saturday, rides with 500324 / 500325 at the Dollar Demo
        'delivery_groups': {
            'saturday': {
                'day_of_week': 5,   # Saturday
                'parity': 'odd',
                'store_quantities': {
                    '70012009': 50,   # FS Dollar Demo Demoville
                    '70012010': 50,   # FS Dollar Demo Northfield
                },
            },
        },
    },
    '500327': {
        'name': 'MOCK UP STICKS HOT CHILI 240G I12',
        'lead_time_days': 3,
        'shelf_life_days': 90,
        'total_units': 24,          # two 12-trays, one per Provisions Demo store
        # Rides with the 500323 Tuesday group (Provisions Demo only)
        'delivery_groups': {
            'tuesday': {
                'day_of_week': 1,   # Tuesday
                'store_quantities': {
                    '70012005': 12,   # Demo Provisions Demo
                    '70012006': 12,   # Demo Provisions Demo
                },
            },
        },
    },
}

STORE_ORDER = ['70012004', '70012002', '70012001', '70012003',
               '70012005', '70012006', '70012007', '70012008',
               '70012009', '70012010', '70012011']

STORE_NAMES = {
    '70012004': 'FICTIONAL MARKET DEMO 4',
    '70012002': 'FICTIONAL CO-OP DEMO 2',
    '70012001': 'FICTIONAL GROCERY DEMO 1',
    '70012003':  'FICTIONAL VALUE FOODS DEMO 3',
    '70012005': "FICTIONAL PROVISIONS DEMO 5",
    '70012006': "FICTIONAL PROVISIONS DEMO 6",
    '70012007': "FICTIONAL CORNER DEMO 7",
    '70012008': 'FICTIONAL WHOLESALE DEMO 8',
    '70012009': 'FICTIONAL DOLLAR DEMO 9',
    '70012010': 'FICTIONAL DOLLAR DEMO 10',
    '70012011':  'FICTIONAL VALUE FOODS DEMO 11',
}


# ─── Date helpers ──────────────────────────────────────────────────────────────

def get_target_monday(week_offset: int = 0):
    """
    Return the next Monday that is the delivery target.

    week_offset: TESTING ONLY — shift the target forward by N whole weeks so a
    live run can exercise a future (even or odd) week without waiting for it.

    If today IS Monday we skip today (this morning's delivery is already
    arriving) and target the following Monday (+7 days).

    Returns
    -------
    tuple: (target_date: date, offset_days: int, iso_week: int)
        target_date  — the Monday we intend to order for
        offset_days  — calendar days from today to that Monday
        iso_week     — ISO week number of that Monday
    """
    today = datetime.now().date()
    weekday = today.weekday()       # Mon=0 … Sun=6

    if weekday == 0:
        days_ahead = 7              # today is Monday — skip to next Monday
    else:
        days_ahead = (7 - weekday) % 7

    days_ahead += 7 * week_offset
    target = today + timedelta(days=days_ahead)
    iso_week = target.isocalendar()[1]
    return target, days_ahead, iso_week


def get_target_weekday(day_of_week: int, week_offset: int = 0):
    """
    Return (target_date, offset_days) for the next occurrence of `day_of_week`
    in the same target ISO week as get_target_monday(week_offset).

    day_of_week: 0=Monday, 1=Tuesday, ... 5=Saturday, 6=Sunday
    """
    target_monday, monday_offset, iso_week = get_target_monday(week_offset)
    day_offset = day_of_week  # Mon=0, so Tuesday=+1, Saturday=+5
    target = target_monday + timedelta(days=day_offset)
    offset = monday_offset + day_offset
    return target, offset


def is_order_week(iso_week: int) -> bool:
    """Return True when the given ISO week number is an ORDER week (even)."""
    return (iso_week % 2) == ORDER_WEEK_PARITY


def _group_active(grp: dict, even_week: bool, product_weekly: bool = False) -> bool:
    """True if a delivery group fires on this run given the target week parity."""
    if product_weekly:
        return True
    parity = grp.get('parity', 'even')
    if parity == 'any':
        return True
    if parity == 'odd':
        return not even_week
    return even_week


def active_store_writes(cfg: dict, store_id: str, even_week: bool,
                        target_monday, monday_offset: int,
                        week_offset: int = 0) -> list:
    """
    Return [(group_name, qty, target_date, offset_days)] that `store_id` takes
    for this product on this run, honouring per-group parity. A store may
    appear in several groups (Mon tray + Thu top-up), so all matches are kept.
    Flat `store_quantities` products count as a single even-parity Monday group.
    """
    weekly = cfg.get('weekly', False)
    writes = []
    if 'delivery_groups' in cfg:
        for grp_name, grp in cfg['delivery_groups'].items():
            if not _group_active(grp, even_week, weekly):
                continue
            sq = grp['store_quantities'].get(store_id)
            if sq is not None:
                t_date, t_off = get_target_weekday(grp['day_of_week'], week_offset)
                writes.append((grp_name, sq, t_date, t_off))
    elif even_week or weekly:
        sq = cfg.get('store_quantities', {}).get(store_id)
        if sq is not None:
            writes.append(('monday', sq, target_monday, monday_offset))
    return writes


def active_units(cfg: dict, even_week: bool) -> int:
    """Total units this product ships on this run (sum of groups that fire)."""
    weekly = cfg.get('weekly', False)
    if 'delivery_groups' in cfg:
        return sum(
            sum(grp['store_quantities'].values())
            for grp in cfg['delivery_groups'].values()
            if _group_active(grp, even_week, weekly)
        )
    return cfg['total_units'] if (even_week or weekly) else 0


# ─── Token helpers ─────────────────────────────────────────────────────────────

def tracks_tokens(cfg: dict) -> bool:
    """True if this product keeps a FIFO token ledger."""
    return bool(cfg.get('track_tokens', TRACK_TOKENS_DEFAULT))


def any_tracks_tokens() -> bool:
    return any(tracks_tokens(c) for c in BIWEEKLY_PRODUCTS.values())


def _get_token_parser():
    """Return a ReturnsInvoiceParser configured for biweekly products."""
    from Application_env.ai_orchestrator.returns_invoice_parser import ReturnsInvoiceParser
    return ReturnsInvoiceParser(store_id=STORE_ID, enforce_return_days=False)


def run_biweekly_maintenance(token_parser, product_id: str):
    """
    Run pre-pipeline token maintenance for one biweekly product:
      1. Expire tokens that have reached BIWEEKLY_SHELF_LIFE_DAYS → marked 'sold'
      2. Log current inventory summary (in_stock / sold / returned / return rate)

    Called at the start of every pipeline run so the token ledger stays current
    even on SKIP weeks (tokens still age and expire).
    """
    cfg = BIWEEKLY_PRODUCTS.get(product_id, {})
    name = cfg.get('name', product_id)
    shelf_life = cfg.get('shelf_life_days', BIWEEKLY_SHELF_LIFE_DAYS)
    logger.info(f"  [{product_id}] {name} — token maintenance")

    expire_result = token_parser.expire_tokens(product_id)
    if expire_result.get('success'):
        matured = expire_result.get('tokens_matured_to_sold', 0)
        if matured > 0:
            logger.info(
                f"    {matured} token(s) reached {shelf_life}-day "
                f"shelf life → marked as sold"
            )
    else:
        logger.warning(f"    expire_tokens failed: {expire_result.get('error')}")

    summary = token_parser.get_inventory_summary(product_id)
    if summary.get('success'):
        logger.info(
            f"    Inventory: {summary.get('in_stock', 0)} in_stock  "
            f"{summary.get('sold', 0)} sold  "
            f"{summary.get('returned', 0)} returned  "
            f"| 14d return rate: {summary.get('return_rate_14d', 0):.1f}%"
        )
        if summary.get('oldest_stock_date'):
            logger.info(
                f"    Stock age: oldest={summary['oldest_stock_date']}  "
                f"newest={summary.get('newest_stock_date')}"
            )
    else:
        logger.warning(f"    Could not read inventory: {summary.get('error')}")

    return summary


def create_biweekly_delivery_tokens(token_parser, product_id: str,
                                    arrival_date, total_units: int) -> bool:
    """
    Create FIFO delivery tokens after a confirmed biweekly submit.

    Parameters
    ----------
    token_parser  : ReturnsInvoiceParser instance
    product_id    : e.g. '500301'
    arrival_date  : date — the Monday the delivery will arrive
    total_units   : total units ordered across all stores

    Returns True on success.
    """
    date_str = str(arrival_date)
    batch_id = f"HUB-BIWEEKLY-{date_str}-{product_id}"
    cfg = BIWEEKLY_PRODUCTS.get(product_id, {})

    shelf_life = cfg.get('shelf_life_days', BIWEEKLY_SHELF_LIFE_DAYS)

    existing = token_parser.get_tokens_by_batch(product_id, batch_id)
    if existing and len(existing) > 0:
        logger.info(
            f"    [{product_id}] Batch {batch_id} already exists "
            f"({len(existing)} tokens) — skipping"
        )
        return True

    result = token_parser.add_delivery_tokens(
        product_id=product_id,
        quantity=total_units,
        arrival_date=date_str,
        batch_id=batch_id,
        shelf_life_days=shelf_life,
    )

    if result.get('success'):
        logger.info(
            f"    [{product_id}] Created {total_units} delivery tokens "
            f"(arrival={date_str}, expires={result.get('expiration_date')}, "
            f"shelf={shelf_life}d)"
        )
        return True
    else:
        logger.error(
            f"    [{product_id}] Token creation failed: {result.get('error')}"
        )
        return False


# ─── Submit helper ─────────────────────────────────────────────────────────────

def submit_pending_changes(scraper, label: str) -> dict:
    """
    Submit this store's pending ADJ changes, verifying via HUB's counter and
    retrying up to SUBMIT_MAX_ATTEMPTS times. The Bread Store Demo dialog's Submit click
    is occasionally dropped (seen 2026-10-28: first click → no Success dialog,
    counter still 3; second click → Success dialog, counter 0).

    Called once PER STORE. HUB turns the counter YELLOW and refuses to submit
    when too many changes are pending at once (a 102-change batch was refused
    on 2026-10-28; 46 had been fine). Per-store batches stay well under that.

    Returns {'success': bool, 'orders': int, 'before': dict, 'after': dict,
             'error': str, 'attempts': int}
    """
    last = None
    for attempt in range(1, SUBMIT_MAX_ATTEMPTS + 1):
        last = _submit_pending_changes_once(scraper, f"{label} try {attempt}")
        last['attempts'] = attempt
        if not last.get('success'):
            return last                       # yellow / no popup / confirm error
        after = last.get('after') or {}
        if not after.get('found') or after.get('count') in (0, None):
            return last                       # counter cleared (or unreadable)
        logger.warning(
            f"  [{label}] attempt {attempt}: counter still {after.get('count')} "
            f"after submit — retrying"
        )
    last['success'] = False
    last['error'] = f"counter never cleared after {SUBMIT_MAX_ATTEMPTS} attempts"
    logger.error(f"  [{label}] {last['error']}")
    return last


def _submit_pending_changes_once(scraper, label: str) -> dict:
    """One submit attempt: clear filter, click counter, confirm, settle, re-read."""
    out = {'success': False, 'orders': 0, 'before': None, 'after': None, 'error': None}
    try:
        scraper.search_product('')
        time.sleep(2)
    except Exception as e:
        logger.warning(f"  [{label}] could not clear product filter: {e}")

    before = scraper.read_submit_counter() if hasattr(scraper, 'read_submit_counter') else {}
    out['before'] = before
    logger.info(
        f"  [{label}] submit counter before: count={before.get('count')} "
        f"colour={before.get('colour')}"
    )
    if before.get('found') and before.get('count') == 0:
        out.update(success=True, error='nothing pending')
        logger.info(f"  [{label}] nothing pending — no submit needed")
        return out
    if before.get('colour') == 'yellow':
        out['error'] = f"counter YELLOW ({before.get('count')} pending) — batch too large for HUB"
        logger.error(f"  [{label}] {out['error']}")
        return out

    logger.info(f"  [{label}] submitting pending ADJ changes...")
    res = scraper.click_green_submit_button()
    if not res.get('success') or not res.get('popup_appeared'):
        out['error'] = res.get('error', res.get('message', 'unknown'))
        logger.error(f"  [{label}] submit issue: {out['error']}")
        return out

    orders = res.get('orders', [])
    out['orders'] = len(orders)
    logger.info(f"  [{label}] confirmation popup: {len(orders)} changed orders")

    confirm = scraper.confirm_popup_submit()
    if not confirm.get('success'):
        out['error'] = confirm.get('error', 'confirm failed')
        logger.error(f"  [{label}] confirm failed: {out['error']}")
        return out
    if confirm.get('second_dialog'):
        logger.info(f"  [{label}] Bread Store Demo second confirmation dialog handled")
    logger.info(f"  [{label}] submit confirmed: {confirm.get('message')}")

    # HUB reloads the hub after a submit (~15 s). Wait it out, then wait for
    # the page to be ready before touching anything else.
    logger.info(f"  [{label}] waiting {SUBMIT_SETTLE_SECONDS}s for HUB to reload after submit...")
    time.sleep(SUBMIT_SETTLE_SECONDS)
    try:
        scraper._wait_for_page_ready(timeout=30)
    except Exception as e:
        logger.warning(f"  [{label}] page-ready wait after submit: {e}")
    time.sleep(1)
    after = scraper.read_submit_counter() if hasattr(scraper, 'read_submit_counter') else {}
    out['after'] = after
    if after.get('found') and after.get('count') not in (0, None):
        logger.warning(
            f"  [{label}] counter still shows {after.get('count')} pending after submit"
        )
    out['success'] = True
    return out


# ─── Main pipeline ─────────────────────────────────────────────────────────────

def run_biweekly_pipeline(scraper, dry_run: bool = False,
                          force_order: bool = False,
                          force_odd: bool = False,
                          week_offset: int = 0,
                          only_stores: list = None) -> dict:
    """
    Run the bi-weekly Mock up ordering pipeline using an already-open
    Chrome session.

    Steps
    -----
    1. Token maintenance (expire aged tokens, log inventory) for all 3 products
       — runs every day regardless of ORDER/SKIP week so the ledger stays current
    2. Compute target Monday and check ISO week parity
    3. SKIP week  → log and return early  (bypassed when force_order=True)
    4. ORDER week → for each store: switch → search each product → write ADJ
    5. Submit biweekly changes (own submit, separate from MLP)
    6. Create FIFO delivery tokens for each product after confirmed submit

    Parameters
    ----------
    scraper      : OrderHubScraper — active, logged-in Chrome session
    dry_run      : bool — if True, log decisions but do not write to HUB
    force_order  : bool — if True, treat this run as an EVEN (ORDER) week
                   regardless of the calendar (use for testing only)
    force_odd    : bool — if True, treat this run as an ODD week regardless of
                   the calendar, so 'parity': 'odd' groups fire (testing only)
    only_stores  : list — TESTING ONLY. Restrict the store loop to these HUB
                   store IDs (others are skipped entirely).
    week_offset  : int  — TESTING ONLY. Shift the target week forward by N
                   weeks (parity follows the shifted target) and park the HUB
                   week paginator N weeks later so the shifted dates are on
                   the visible grid. Writes are REAL — revert manually.

    Returns
    -------
    dict with: success, order_week, target_monday, iso_week,
               written, failed, skipped, results
    """
    logger.info("=" * 60)
    logger.info("BIWEEKLY PIPELINE — Mock up products")
    logger.info("=" * 60)

    # ── 1. Daily token maintenance (always runs) ───────────────────────────────
    logger.info("Running daily token maintenance for biweekly products...")
    try:
        token_parser = _get_token_parser() if any_tracks_tokens() else None
        if token_parser is None:
            logger.info("  Token tracking is off for all biweekly products — skipped")
        for product_id, cfg in (BIWEEKLY_PRODUCTS.items() if token_parser is not None else ()):
            if not tracks_tokens(cfg):
                continue  # token tracking disabled for this product
            run_biweekly_maintenance(token_parser, product_id)
    except Exception as e:
        logger.warning(f"Token maintenance error (non-fatal): {e}")
        token_parser = None

    # ── 2. Week / date logic ───────────────────────────────────────────────────
    target_date, offset_days, iso_week = get_target_monday(week_offset)
    ordering = is_order_week(iso_week)
    if week_offset:
        logger.warning(
            f"  [WEEK_OFFSET={week_offset:+d}] TEST MODE — target shifted "
            f"{7 * week_offset} days forward to {target_date} (ISO {iso_week}). "
            f"Writes are REAL; revert the grid manually afterwards."
        )
    parity_label = "EVEN → ORDER" if ordering else "ODD  → SKIP"

    logger.info(f"  Today:         {datetime.now().strftime('%Y-%m-%d %A')}")
    logger.info(f"  Target Monday: {target_date}  (+{offset_days} calendar days)")
    logger.info(f"  ISO week:      {iso_week}  — {parity_label}")
    if force_order and force_odd:
        raise ValueError("force_order and force_odd are mutually exclusive")
    if force_order and not ordering:
        logger.info("  [FORCE_ORDER] Week parity override active — forcing EVEN/ORDER mode")
    if force_odd and ordering:
        logger.info("  [FORCE_ODD] Week parity override active — forcing ODD mode")

    # Effective parity for this run (what the delivery groups are filtered on)
    even_week = (ordering or force_order) and not force_odd

    # ── 3. Select products for this run ────────────────────────────────────────
    # A product is in scope if at least one of its delivery groups fires on
    # this week's parity (default 'even'), or it is flagged 'weekly': True.
    products_to_order = {
        pid: cfg for pid, cfg in BIWEEKLY_PRODUCTS.items()
        if active_units(cfg, even_week) > 0
    }
    if not products_to_order:
        logger.info("SKIP WEEK — no bi-weekly orders placed.")
        return {
            'success': True,
            'order_week': False,
            'target_monday': str(target_date),
            'iso_week': iso_week,
            'written': 0,
            'failed': 0,
            'skipped': len(BIWEEKLY_PRODUCTS) * len(STORE_ORDER),
            'results': {},
        }
    if not even_week:
        logger.info(
            f"ODD WEEK — biweekly roster skipped; ordering "
            f"{len(products_to_order)} product(s) with odd/any groups: "
            f"{', '.join(products_to_order)}"
        )

    # ── 4. Write ADJ values ────────────────────────────────────────────────────
    if even_week:
        logger.info(f"ORDER WEEK — writing ADJ for {target_date} (Monday)")
    if dry_run:
        logger.info("  Mode: DRY RUN — no writes to HUB or token DB")

    # Park the paginator on the week before the target Monday: the grid shows
    # that week plus the next, so every target date is on screen. With no
    # offset this is simply the current ISO week (the historical behaviour).
    current_iso_week = (target_date - timedelta(days=7)).isocalendar()[1]

    if not dry_run:
        logger.info(
            f"Ensuring HUB is on week {current_iso_week} before biweekly writes..."
        )
        scraper.navigate_to_week(current_iso_week)
        scraper._wait_for_page_ready(timeout=15)
        time.sleep(1)

    results = {}
    total_written = 0
    total_failed = 0
    submit_results = {}     # store_id -> submit_pending_changes() result
    submits_ok = 0
    submits_failed = 0

    if only_stores:
        logger.warning(f"  [ONLY_STORES] TEST MODE — restricting to {only_stores}")

    for store_id in STORE_ORDER:
        store_name = STORE_NAMES.get(store_id, store_id)
        if only_stores and store_id not in only_stores:
            continue

        # Skip stores with nothing to write this run (e.g. weekly-only runs)
        store_has_products = any(
            active_store_writes(cfg, store_id, even_week, target_date, offset_days,
                                week_offset)
            for cfg in products_to_order.values()
        )
        if not store_has_products:
            continue

        logger.info(f"\n  ── Store: {store_name} ({store_id}) ──")
        store_written = 0

        if not dry_run:
            ok = scraper.switch_to_store(store_id, store_name)
            if not ok:
                logger.error(f"    Could not switch to {store_id} — skipping store")
                for pid, pcfg in products_to_order.items():
                    # Only count failures for products assigned to this store
                    # on this run (parity-filtered)
                    if active_store_writes(pcfg, store_id, even_week,
                                           target_date, offset_days, week_offset):
                        results[f"{store_id}_{pid}"] = {
                            'success': False,
                            'error': 'store switch failed',
                        }
                        total_failed += 1
                continue

            scraper.navigate_to_week(current_iso_week)
            scraper._wait_for_page_ready(timeout=15)
            time.sleep(1)

        for product_id, cfg in products_to_order.items():
            product_name = cfg['name']
            lead = cfg['lead_time_days']

            # Resolve every (qty, target_date) this store takes for this product.
            # A store may appear in more than one delivery group (e.g. a Monday
            # tray plus a Thursday top-up in the same order week), so collect
            # all of them rather than stopping at the first match.
            # list of (group_name, qty, target_date, offset_days), parity-filtered
            writes = active_store_writes(cfg, store_id, even_week,
                                         target_date, offset_days, week_offset)

            if not writes:
                continue  # product not assigned to this store

            logger.info(f"    {product_id} | {product_name}")
            for grp_name, qty, t_date, t_off in writes:
                logger.info(f"      [{grp_name}] qty={qty}  target={t_date}  lead={lead}d")
                if t_off < lead:
                    logger.warning(
                        f"      Target {t_date} is only {t_off} day(s) "
                        f"away (lead={lead}d) — ADJ cell may be locked"
                    )

            def _key(t_date):
                # Keep the historical key shape for single-write products;
                # disambiguate by date only when a store takes multiple writes.
                base = f"{store_id}_{product_id}"
                return base if len(writes) == 1 else f"{base}_{t_date}"

            if dry_run:
                for grp_name, qty, t_date, t_off in writes:
                    logger.info(
                        f"      DRY RUN — would write ADJ={qty} for {t_date} ({grp_name})"
                    )
                    results[_key(t_date)] = {
                        'success': True,
                        'dry_run': True,
                        'qty': qty,
                        'date': str(t_date),
                        'group': grp_name,
                    }
                continue

            # ── Read pipeline once per store × product to get absolute column
            # indices (MLP-style). Immune to HUB's 'Week Totals' column layout
            # changes because read_pipeline captures the real DOM index during
            # the grid scan, and write_adj_cell_by_index addresses that column
            # directly — no offset counting or sibling navigation involved.
            pipeline = scraper.read_pipeline(
                product_id=product_id,
                store_id=store_id,
            )

            if not pipeline.get('success'):
                err = pipeline.get('error', 'unknown')
                logger.error(f"      read_pipeline failed: {err}")
                for grp_name, qty, t_date, t_off in writes:
                    results[_key(t_date)] = {
                        'success': False, 'error': f'read_pipeline: {err}',
                        'store': store_name, 'date': str(t_date), 'group': grp_name,
                    }
                    total_failed += 1
                continue

            adj_dates = pipeline.get('adjustable_dates', [])

            for grp_name, qty, t_date, t_off in writes:
                key = _key(t_date)
                target_entry = next(
                    (d for d in adj_dates if d.get('date') == str(t_date)),
                    None,
                )

                if target_entry is None:
                    available = [d.get('date') for d in adj_dates]
                    logger.error(
                        f"      Target {t_date} not found in adjustable_dates"
                    )
                    logger.info(f"      Available adjustable dates: {available}")
                    results[key] = {
                        'success': False,
                        'error': f'Target {t_date} not in adjustable_dates: {available}',
                        'store': store_name,
                        'date': str(t_date),
                        'group': grp_name,
                    }
                    total_failed += 1
                    continue

                col_index = target_entry['column_index']
                logger.info(
                    f"      Target {t_date} found at DOM column {col_index}"
                )

                # ── Write using absolute column index ────────────────────────────
                write_result = scraper.write_adj_cell_by_index(
                    product_id=product_id,
                    column_index=col_index,
                    adj_value=qty,
                )

                if write_result.get('success'):
                    logger.info(
                        f"      WRITTEN: ADJ={qty}  col={col_index}  "
                        f"store={store_name}  date={t_date}"
                    )
                    results[key] = {
                        'success': True,
                        'qty': qty,
                        'column_index': col_index,
                        'date': str(t_date),
                        'store': store_name,
                        'group': grp_name,
                    }
                    total_written += 1
                    store_written += 1
                else:
                    err = write_result.get('error', 'unknown')
                    logger.error(
                        f"      FAILED: write_adj_cell_by_index col={col_index} — {err}"
                    )
                    results[key] = {
                        'success': False,
                        'error': err,
                        'column_index': col_index,
                        'store': store_name,
                        'date': str(t_date),
                        'group': grp_name,
                    }
                    total_failed += 1

        # ── Per-store submit ─────────────────────────────────────────────────
        # Submit this store's batch now so HUB never sees an oversized
        # (yellow) pending set. Dry runs skip this entirely.
        if not dry_run and store_written > 0:
            sub = submit_pending_changes(scraper, store_name)
            submit_results[store_id] = sub
            if sub.get('success'):
                submits_ok += 1
            else:
                submits_failed += 1
                if (sub.get('before') or {}).get('colour') == 'yellow':
                    # HUB is refusing the batch; writing more stores would
                    # only pile onto a queue that cannot be submitted.
                    logger.error(
                        "  Aborting remaining stores — pending queue is YELLOW "
                        "(too large). Submit manually in HUB, then re-run; "
                        "ADJ rewrites are idempotent."
                    )
                    break

    logger.info(
        f"\nBiweekly write phase: {total_written} written, {total_failed} failed; "
        f"store submits: {submits_ok} ok, {submits_failed} failed"
    )

    # ── 5. Final sweep ────────────────────────────────────────────────────────
    # Everything should already be submitted per store. If anything is still
    # pending (e.g. a store submit failed), try once more here.
    submit_confirmed = False
    if dry_run:
        submit_confirmed = True   # treat dry run as "confirmed" for token logic
    elif total_written > 0:
        leftover = scraper.read_submit_counter() if hasattr(scraper, 'read_submit_counter') else {}
        if leftover.get('found') and (leftover.get('count') or 0) > 0:
            logger.warning(
                f"Final sweep: {leftover.get('count')} change(s) still pending "
                f"(colour={leftover.get('colour')}) — retrying submit once"
            )
            sweep = submit_pending_changes(scraper, 'final-sweep')
            submit_results['final-sweep'] = sweep
            if sweep.get('success'):
                submits_ok += 1
            else:
                submits_failed += 1
        submit_confirmed = submits_failed == 0 and submits_ok > 0

    # ── 6. Create FIFO delivery tokens after confirmed submit ──────────────────
    if submit_confirmed and token_parser is not None:
        logger.info(f"\nCreating delivery tokens for {target_date}...")
        for product_id, cfg in products_to_order.items():
            if not tracks_tokens(cfg):
                logger.info(f"  [{product_id}] token tracking disabled — skipping")
                continue
            # Only the groups that fired this run (parity-filtered); on an
            # even week with no odd groups this equals cfg['total_units'].
            run_units = active_units(cfg, even_week)
            if run_units <= 0:
                continue
            if dry_run:
                logger.info(
                    f"  DRY RUN — would create {run_units} tokens for "
                    f"{product_id} arriving {target_date}"
                )
                continue
            try:
                create_biweekly_delivery_tokens(
                    token_parser, product_id, target_date, run_units
                )
            except Exception as e:
                # Orders are already submitted at this point; a token-ledger
                # failure must not crash the run or mask the HUB result.
                logger.error(
                    f"  [{product_id}] token creation raised (non-fatal): {e}"
                )

        # Log post-submit inventory for each product
        logger.info("Post-submit inventory:")
        for product_id, cfg in products_to_order.items():
            if not tracks_tokens(cfg):
                continue
            try:
                summary = token_parser.get_inventory_summary(product_id)
            except Exception as e:
                logger.warning(f"  [{product_id}] inventory summary unavailable: {e}")
                continue
            if summary.get('success'):
                logger.info(
                    f"  [{product_id}] in_stock={summary.get('in_stock', 0)}  "
                    f"sold={summary.get('sold', 0)}  "
                    f"returned={summary.get('returned', 0)}"
                )

    logger.info("=" * 60)
    logger.info("BIWEEKLY PIPELINE COMPLETE")
    logger.info("=" * 60)

    return {
        'success': total_failed == 0 and submits_failed == 0,
        'order_week': even_week,
        'weekly_only': not even_week,
        'target_monday': str(target_date),
        'iso_week': iso_week,
        'written': total_written,
        'failed': total_failed,
        'skipped': 0,
        'submits_ok': submits_ok,
        'submits_failed': submits_failed,
        'submit_results': submit_results,
        'results': results,
    }


# ─── Standalone entry point ────────────────────────────────────────────────────

def main():
    """
    Run the biweekly pipeline as a standalone script.

    Usage
    -----
        python -m Application_env.ai_orchestrator.biweekly_manager [options]

    Options
    -------
        --visible       Open Chrome visibly (non-headless) — default: headless
        --dry-run       Log decisions only, do not write to HUB or token DB
        --force-order   Bypass week-parity check and force ORDER mode (for testing)

    Examples
    --------
        # Visible test with forced order mode (safe on any day of the week)
        python -m Application_env.ai_orchestrator.biweekly_manager --visible --force-order

        # Dry run to check week parity logic
        python -m Application_env.ai_orchestrator.biweekly_manager --dry-run

        # Live run respecting normal week parity (production equivalent)
        python -m Application_env.ai_orchestrator.biweekly_manager
    """
    import sys
    import argparse
    import json

    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
    )

    parser = argparse.ArgumentParser(
        description='Biweekly Mock up pipeline — standalone runner'
    )
    parser.add_argument('--visible',     action='store_true',
                        help='Open Chrome visibly (non-headless)')
    parser.add_argument('--dry-run',     action='store_true',
                        help='Log decisions only — no writes to HUB or token DB')
    parser.add_argument('--only-store', action='append', default=None, metavar='STORE_ID',
                        help='TESTING: restrict to this HUB store ID (repeatable)')
    parser.add_argument('--week-offset', type=int, default=0, metavar='N',
                        help='TESTING: shift target week forward by N weeks (writes are real)')
    parser.add_argument('--force-odd',   action='store_true',
                        help='Treat this run as an ODD week (fires parity=odd groups only; testing)')
    parser.add_argument('--force-order', action='store_true',
                        help='Force ORDER mode regardless of ISO week parity (testing)')
    args = parser.parse_args()

    from Application_env.ai_orchestrator.custom_selenium_order_hub_tools import OrderHubScraper

    logger.info("Biweekly standalone runner starting...")
    logger.info(f"  headless={not args.visible}  dry_run={args.dry_run}  "
                f"force_order={args.force_order}  force_odd={args.force_odd}  "
                f"week_offset={args.week_offset}")

    scraper = OrderHubScraper(headless=not args.visible)

    try:
        if not scraper.setup_driver():
            logger.error("Chrome driver failed to start")
            sys.exit(1)

        if not scraper.navigate_to_ordering_hub():
            logger.error("Could not reach HUB ordering hub")
            sys.exit(1)

        result = run_biweekly_pipeline(
            scraper,
            dry_run=args.dry_run,
            force_order=args.force_order,
            force_odd=args.force_odd,
            week_offset=args.week_offset,
            only_stores=args.only_store,
        )

        print("\n" + "=" * 60)
        print("RESULT:")
        print(json.dumps(result, indent=2, default=str))
        print("=" * 60)

        sys.exit(0 if result.get('success') else 1)

    except Exception as e:
        logger.error(f"Standalone runner error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        logger.info("Closing Chrome...")
        try:
            scraper.close()
        except Exception:
            pass


if __name__ == '__main__':
    main()
