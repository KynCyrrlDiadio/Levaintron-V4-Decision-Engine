OrderHub AI Manager & Monitoring System
Overview
The OrderHub AI Manager & Monitoring System is an advanced AI-powered ordering system designed for GROCERY DEMO EASTFIELD and 33 other stores. Its primary purpose is to streamline grocery ordering operations through intelligent orchestration and automated orderhub.example navigation. Key capabilities include a natural language ordering interface, multi-store automation via Selenium, and a 156-product tray factor database. The system incorporates a quad LLM backend (local Qwen 2.5, Groq, OpenAI API, or Gemini) with a two-stage privacy-first catalog workflow: (1) Local Qwen parses sensitive PDF catalogs (100% private, stays on machine), (2) Cloud LLM reads sanitized JSON for ordering decisions (ultra-fast). The system integrates with a legacy QuadBot monitoring system for 24/7 order verification. The business vision is to provide a robust, AI-driven solution for efficient and error-free grocery ordering, offering significant market potential for retail automation.

User Preferences
Preferred communication style: Simple, everyday language.

Recent Changes (November 2025)
FIFO SYSTEM VALIDATED WITH PRODUCTION DATA - Critical bug fixes deployed and 1,200-unit inventory baseline complete. Fixed Bug #1: Missing database commit in generate_tokens.py causing baseline tokens to vanish on script exit (added db.conn.commit() before close). Fixed Bug #2: Wrong shelf life in products table (updated all 156 products from 10 days → 12 days using fix_shelf_life.py). System now correctly tracks: Nov 5 expiration (253 baseline units), Nov 11 expiration (528 Oct 30 delivery units), Nov 12 expiration (419 Oct 31 delivery units). FIFO returns processing validated: 16 units removed from oldest batches (14 from baseline, 2 from Oct 31 delivery due to missing Mock up count). Duplicate invoice prevention working. Complete production workflow tested: clear_tokens.py → generate_tokens.py (6-day baseline) → parse_invoice.py (Oct 30 delivery) → parse_invoice.py (Oct 31 delivery) → parse_invoice.py (Oct 31 returns). System ready for autonomous AI agent development with real Market Demo store data (November 2, 2025)
FIFO SALES TRACKING SYSTEM DEPLOYED - Complete First-In-First-Out inventory and sales tracking system operational with 12-day (1.7 weeks) shelf life. Individual product tokenization with timestamp tracking: Each token has arrival_date, expiration_date (arrival + 12 days), status (in_stock/sold/returned), and consumed_date. FIFO logic: Returns invoice removes OLDEST tokens first (real-world behavior). Sales tracking: Tokens surviving 12 days without returns = SOLD to customers. Daily cleanup script marks expired unsold tokens as sales. Database schema includes consumed_date field for precise sales reporting. Complete workflow: import_returns_invoice.py (FIFO expired removal) → generate_tokens.py (12-day expiration) → import_delivery_invoice.py (new arrivals) → daily_sales_cleanup.py (sales tracking). New methods: create_product_token(), process_daily_cleanup(), get_sales_report(). Documentation: FIFO_SYSTEM_GUIDE.md, TOKEN_GENERATION_GUIDE.md. Real sales data foundation for autonomous AI ordering decisions (November 2, 2025)
AUTONOMOUS INVENTORY SYSTEM OPERATIONAL - Real-time inventory database for Market Demo store fully deployed with 39 products, 267 units baseline (October 30, 2025 physical count). Database cleaned and consolidated after resolving nested directory path issue. System includes: (1) Physical count baseline tracking, (2) Product master data (156 products from tray_factors.db), (3) Transaction history, (4) Sales predictions framework. Ready for autonomous AI decision engine integration. Database: autonomous_inventory/market_demo_inventory.db. Helper scripts: add_physical_count.py, view_inventory.py, query_inventory.py, verify_database.py, cleanup_duplicates.py, consolidate_databases.py (November 2, 2025)
Recent Changes (October 2025)
INDIVIDUAL UNIT ORDERING DEPLOYED - Added dual ordering modes: (1) Tray factor mode for standard ordering, (2) Individual unit mode for exact quantities bypassing tray factors. New place_order_by_units() function in tools.py. Groq AI intelligently selects mode based on user commands. Production tested with 5 successful orders. Documentation: ORDERING_MODES.md (October 29, 2025)
GROQ AI PRODUCTION-READY - Groq backend (openai/gpt-oss-120b 120B model) validated for production use. Ultra-fast performance with 1.8% daily quota usage (18/1,000 requests). Rolling 24-hour rate limit tracking. User feedback: "Groq is incredible, I am hiring it" (October 29, 2025)
TWO-STAGE CATALOG SYSTEM COMPLETE - Hybrid privacy-first approach: Local Qwen parses sensitive PDF catalogs (100% private), Groq reads sanitized JSON for ordering decisions (ultra-fast). New parse_catalog_local.py script + 4 catalog tools integrated. Documentation: CATALOG_QUICKSTART.md, EXAMPLE_CATALOG_WORKFLOW.md (October 29, 2025)
Current Hardware Setup
Production Machine #1: Beelink Mini PC (Fedora)
Role: 24/7 Order Monitoring (QuadBot System)
Status: LIVE - Running Selenium bots scanning orderhub.example
Purpose: First project - dual monitoring system with 5-min scraper + 2-min KynAudit log analyzer
Uptime: Continuous operation for order verification
Development Machine #2: Desktop Workstation (Fedora)
CPU: Ryzen 9 3900x (12-core/24-thread)
RAM: 32GB
GPU: None (temporary)
Current Load: Local Qwen 7B LLM + Groq Ordering Hub
Status: Development & testing environment
Hardware Upgrade in Progress
✅ Purchased: 2x RTX 5060 Ti (16GB VRAM each = 32GB total)
⏳ Pending: Motherboard, PSU (for dual GPU), RAM upgrade (64GB or 128GB), case, watercooler, fans
🎯 Target: Multi-tenant production deployment with local AI capability + cloud Groq fallback
Current Focus (November 2025)
🚀 AUTONOMOUS AGENT DEVELOPMENT - Building AI that operates independently without human commands
✅ Database layer complete (1,200-unit inventory baseline validated with real Market Demo data)
✅ FIFO system validated (bug fixes deployed, production-ready)
⏳ AI decision engine (autonomous ordering logic based on real inventory)
⏳ Groq integration (connect inventory to ordering system)
⏳ Photo-based counting (GPT-4 Vision / YOLOv8 for automated shelf counts)
Next Steps (Planned)
Autonomous Market Demo Pilot - Deploy fully autonomous ordering agent for Market Demo store as test run
Computer Vision Integration - GPT-4 Vision or YOLOv8 custom model for automated physical inventory counts from photos
Complete Hardware Upgrade - Install dual RTX 5060 Ti, upgrade to 64-128GB RAM, new PSU/cooling for production-grade workstation
Docker Containerization - Dockerize Python backend with FastAPI (16-32 workers), Redis cache, PostgreSQL, Selenium Grid, resource limits for 100+ concurrent users
Flutter Mobile App - Build native iOS/Android app with voice command interface, token-gated multi-user access
REST API Development - Create FastAPI backend to connect Flutter frontend to Python ordering system and database
Multi-Tenant Architecture - Design secure isolated environments for multiple users with Docker Compose (not Kubernetes - overkill for 2-server setup)
System Architecture
UI/UX Decisions
Web Interface: Interacts with the Angular-based ordering interface using Selenium-based Chrome browser automation.
Automated Navigation: Supports multi-page navigation, data extraction, and automatic store switching (e.g., GROCERY DEMO Eastfield - ID: 70012001).
Stealth Operation: Employs Chrome DevTools Protocol for driverless, stealthy operation to bypass bot detection.
Technical Implementations
Core Language: Python with an object-oriented, modular design.
LLM Backend: Features a quad LLM architecture allowing selection between local Qwen (privacy, $0 cost), Groq (speed, free), OpenAI API (premium speed), and Gemini (free, fast).
Autonomous Inventory System: Real-time inventory tracking with product tokenization, expiration management, and AI decision engine. Uses actual store data (physical counts, deliveries, year-over-year sales predictions, returns) to simulate real shelf inventory and make autonomous ordering decisions.
Catalog System: Two-stage hybrid system for processing PDF catalogs locally (private) and using sanitized JSON for ordering decisions via LLMs.
Monitoring: Dual monitoring system (primary scraper at 5-min intervals, KynAudit log analyzer at 2-min intervals) for data validation.
State & Logging: JSON-based state persistence and comprehensive file-based logging with rotation and cleanup.
Notifications: SMTP-based email and Twilio SMS for real-time alerts.
Browser Management: Sophisticated browser control, session management, and auto-restart with anti-detection measures (fingerprint masking, user agent cycling, IP rotation via ProtonVPN/OpenVPN CLI).
Driverless Technology: Utilizes native Chrome DevTools Protocol for enhanced performance, reliability, and anti-detection, including advanced protocol features like performance monitoring, visual evidence capture, enhanced Angular detection, position-based element interaction, and debugging.
Order Submission: Active bot for automated "Submit" button clicks and order change capture from popups.
Master Orchestrator System: Variable timing synchronization architecture for intelligent gap coverage during IP rotations and process kills, ensuring dynamic dual-manager coordination with overlap guarantees and entropy-based timing variance.
Feature Specifications
Product Monitoring: Tracks over 175 products with high accuracy.
Real-time Alerts: Instant email and SMS notifications for Final Order changes.
Historical Data: Stores order snapshots and change history in an SQLite database.
Customer Mapping: Maps customer IDs to business names for clearer logging.
Multi-Store & Multi-Iteration Support: Enhanced support for complex multi-store operations with increased iteration limits.
Quad-Bot Architecture: Supports up to four simultaneous bot instances for resilience and coverage.
System Design Choices
Modularity: Clear separation of concerns for independent development and maintenance.
Resilience: Automatic recovery from network issues, browser freezes, and crashes.
Scalability: Capable of monitoring numerous products and managing multiple bot instances.
Automation: Unattended operation with auto-startup, passwordless IP rotation, and comprehensive session management.
Cross-Environment Compatibility: Optimized for Replit, Fedora, and other Linux distributions.
External Dependencies
Web Technologies
orderhub.example.ca: The primary ordering hub web target.
Selenium WebDriver: (Primarily legacy) For web automation.
ChromeDriver: WebDriver for Chrome.
Python Libraries
selenium: Web automation.
requests: HTTP client.
sqlite3: Database operations.
schedule: Task scheduling.
pathlib: File system operations.
datetime/pytz: Timezone handling.
Twilio: SMS notifications.
pexpect: Automating interactive processes.
websockets: Chrome DevTools Protocol communication.
langchain: For LLM orchestration.
qwen_transformers: For local Qwen LLM.
groq: For Groq API integration.
openai: For OpenAI API integration.
System Dependencies
Chrome/Chromium: Browser engine.
ChromeDriver v129: Specific WebDriver version.
Fedora Linux: Primary optimized operating environment.
ProtonVPN/OpenVPN CLI: For IP rotation.
xdotool: For GUI automation (alternative VPN control).
