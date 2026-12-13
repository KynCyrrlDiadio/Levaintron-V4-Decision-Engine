"""
Real Data Simulation Tests
==========================

Full bread inventory simulations using real seasonal data from PostgreSQL.
These simulations test MLP ordering decisions against actual store demand patterns.

Modules:
    mlp_bread_simulator    - Original v1 simulator (synthetic sine wave demand)
    mlp_bread_simulator_v4 - Uses real PostgreSQL seasonal data, FIFO batch tracking

Usage (from project root ~/Levaintron-V4-Decision-Engine):
    python -m tests.real_data_simulation.mlp_bread_simulator_v4 --days 365 --start 2025-01-01
    python -m tests.real_data_simulation.mlp_bread_simulator_v4 --days 730 --start 2025-01-01 --show
"""
