# Bread MLP Ordering System (Levaintron)

## Overview

The Bread MLP Ordering System, codenamed Levaintron, is a hybrid AI decision engine designed for efficient bread inventory management. It combines a high-speed Multi-Layer Perceptron (MLP) decision engine for rapid ordering decisions with a large language model (LLM) for conversational explanations. The system specifically handles bread with a 12-day shelf life and a 3-day order lead time, utilizing FIFO token-based inventory tracking. Returns are processed bi-weekly to align with invoicing schedules. The MLP boasts a low return rate (0.8%), minimal stockout days (1.6%), and negligible waste, demonstrating high efficiency. The accompanying LLM provides detailed explanations of MLP decisions, inventory concepts, and general conversational capabilities.

## User Preferences

Preferred communication style: Simple, everyday language.

## System Architecture

### Frontend Architecture
- **Framework**: React 18 with TypeScript
- **Routing**: Wouter
- **State Management**: TanStack React Query
- **UI Components**: shadcn/ui (built on Radix UI)
- **Styling**: Tailwind CSS with CSS variables (light/dark mode)
- **Build Tool**: Vite

### Backend Architecture
- **Framework**: Express.js 5 on Node.js
- **Language**: TypeScript (ES modules)
- **API Pattern**: RESTful endpoints (`/api/*`)
- **MLP Engine**: Simulated neural network classifier (`server/mlp-engine.ts`) for 0/5/10 classification.

### MLP Training & Simulation (Python)
- **Location**: `Application_env/ai_orchestrator/mlp_engine/`
- **Model**: PyTorch MLP (3,107 parameters)
- **Training**: GPU-accelerated (`scripts/train_mlp.py`)
- **Simulator**: 3-year FIFO simulation (`tests/mlp_bread_simulator.py`)
- **Decision Tools**: `Application_env/ai_orchestrator/mlp_decision_tools.py`

### Data Layer
- **ORM**: Drizzle ORM (PostgreSQL dialect)
- **Schema**: `shared/schema.ts` (shared)
- **Database Tables**: `products` (156 items, merged schema), `training_data`, `predictions`, `orders`, `training_runs`, `system_logs`, `seasonal_sales_data`, `returns_invoices`
- **Product Catalog**: 156 products loaded from Fedora `levaintron_demo`, all bread category. Only SKU 500101 has `mlp_enabled = true`.
- **Validation**: Zod schemas (generated from Drizzle)
- **Schema Merge**: Products table has unified columns from both Dashboard (delivery_days, lead_time_days, return_days, is_active, mlp_enabled) and Fedora (category, reorder_point, reorder_quantity). Migration script at `deploy/migrate_products_schema.sql`.
- **MLP Orchestrator Pattern**: Pipeline checks `mlp_enabled = true` to decide which products to run. Currently only 500101. Future products get their own trained model files.

### Build System
- **Development**: Vite dev server (HMR, proxied via Express)
- **Production**: Vite builds static assets, esbuild bundles server
- **Database Migrations**: Drizzle Kit (`db:push`)

### Key Design Decisions

1.  **Real PyTorch MLP**: A trained neural network with 3,107 parameters, running on a GPU.
2.  **FIFO Batch Tracking**: Realistic inventory simulation with 12-day shelf life and exact expiration tracking.
3.  **Stock-Aware Ordering**: Dynamic ordering based on inventory levels (target 7-15 loaves), with MLP decisions trusted within this range.
4.  **3-Day Order Lead Time**: Orders can be modified 3+ days in advance.
5.  **Shared Schema**: Database schemas defined once and shared between frontend and backend for type safety.
6.  **Monorepo Structure**: Organized client, server, and shared code within a single repository.
7.  **Component Library**: Utilizes shadcn/ui components for full customization.
8.  **Pipeline Integration**: Fully wired pipeline from HUB read to MLP decision to Selenium write to submit + verify to PostgreSQL log. The system processes orders in raw pieces, removing tray conversion logic from the core pipeline.
9.  **Returns-Aware MLP**: Incorporates a rolling 30-day return rate as an input feature for the MLP to optimize ordering and reduce returns.
10. **Submit + Verify Flow**: After writing ADJ values, clicks green submit button on HUB, scrapes confirmation popup for CLI review, waits for human confirm, then double-scrapes pipeline to verify submissions went through (catches HUB multi-submit failures). DB logging only happens after verification.
11. **Post-Submit DB Logging**: All decision logging to `mlp_order_log` is deferred until after submit + verification. The `verified` column tracks whether the double-scrape confirmed the submission.

## Deployment Architecture (Fedora Compute Cluster)

### Self-Hosted on Fedora 43
- **Dashboard**: Express + React at `localhost:5000`, runs as `levaintron-dashboard.service`
- **Pipeline**: Python MLP + headless Selenium (`tests/run_pipeline_autonomous.py`), runs as `levaintron-pipeline.service` (one-shot)
- **Pipeline Mode**: Fully non-interactive — store 70012004 and product 500101 hardcoded, headless Chrome, no manual prompts, auto-confirms all dialogs
- **Delivery Day Filter**: Only orders for Mon/Tue/Thu/Fri — skips Wed/Sat/Sun (set in `VALID_DELIVERY_DAYS` in `run_pipeline_autonomous.py`)
- **Scheduler**: `levaintron-pipeline.timer` triggers daily Mon-Fri at 6 AM
- **Interactive Mode**: `tests/test_full_pipeline_live.py` still available for manual testing with visible Chrome
- **Remote Access**: Tailscale mesh VPN for phone access from anywhere
- **Deploy script**: `deploy/deploy.sh` builds, installs systemd units, enables services
- **Tailscale setup**: `deploy/setup-tailscale.sh` installs and configures secure remote access

### Product Catalog API (server/routes.ts)
- `GET /api/products` — list all products (filters: `?mlp_enabled=true`, `?is_active=true`)
- `GET /api/products/:productId` — get single product by product_id
- `PATCH /api/products/:productId` — update product fields (mlp_enabled, reorder_point, etc.)
- `GET /api/products/mlp/enabled` — list only MLP-enabled active products

### Pipeline Control API (server/pipeline-manager.ts)
- `POST /api/pipeline/trigger` — spawn pipeline run (dry_run or live mode)
- `GET /api/pipeline/status` — current run state (idle/running/completed/failed)
- `POST /api/pipeline/abort` — kill running pipeline
- `GET /api/pipeline/history` — recent run history
- `GET /api/pipeline/output` — live stdout from running pipeline
- `GET /api/pipeline/orders` — recent MLP decisions from `mlp_order_log`
- `GET /api/system/health` — server health (CPU, memory, GPU, disk)

### Dashboard Pages
- `/` — Main MLP dashboard (predictions, orders, training)
- `/seasonal` — Seasonal trend visualization
- `/control` — Remote pipeline control panel (mobile-friendly)

## External Dependencies

### Database
- **PostgreSQL**: Primary database for all application data.

### Third-Party Libraries
- **Radix UI**: Provides accessible UI primitive components.
- **TanStack Query**: Manages asynchronous state and data caching.
- **Zod**: Used for runtime schema validation.
- **date-fns**: Utilities for date manipulation.
- **class-variance-authority**: Facilitates component variant management for styling.

### Development Tools
- **Replit Plugins, dev tooling**: Used during development for error overlay, cartographer, and dev banner.
- **TypeScript**: Enforced with strict mode and bundler module resolution.

## Planned Features (Next Session)
- **Week Paginator**: On Fridays, Selenium should scrape the current week AND navigate to the next week to read/order ahead (e.g., Friday of week 9 → scrape week 9, then switch to week 10 and scrape again). MLP should be able to place orders into the next week on Fridays to cover Mon/Tue delivery.