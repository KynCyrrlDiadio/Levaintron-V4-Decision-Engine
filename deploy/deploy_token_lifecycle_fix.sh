#!/usr/bin/env bash
# Deploy the token-lifecycle fix (5 files) to Beelink production.
# Pre-flight refuses to run if Beelink's files no longer match the baseline pulled 2026-09-17 20:17.
set -euo pipefail
B=demo@100.64.0.10
R=/home/demo/Levaintron-V4-Decision-Engine
L=/home/demo/Levaintron-V4-Decision-Engine
STAMP=token_lifecycle_fix_20260917
# md5 of each file on Beelink at baseline pull (2026-09-17 20:17 MDT, Beelink HEAD af9efb1)
declare -A BASEMD5=(
  [Application_env/ai_orchestrator/mlp_inventory_bridge.py]=fb8ab62eccaee327ec13d086d53e4473
  [Application_env/ai_orchestrator/returns_invoice_parser.py]=52efb020d01a5006ced7852c59989f5d
  [Application_env/ai_orchestrator/database_crumbs/Autonomous_Inventory/inventory_database_pg.py]=953f5572032b4c7dbb6b59baae71d127
  [tests/run_pipeline_autonomous.py]=801e0dd166c00048b26064884aa67640
  [dashboard/server/routes.ts]=812d95663093543d8bf44573d2596fb9
)
FILES=(
  Application_env/ai_orchestrator/mlp_inventory_bridge.py
  Application_env/ai_orchestrator/returns_invoice_parser.py
  Application_env/ai_orchestrator/database_crumbs/Autonomous_Inventory/inventory_database_pg.py
  tests/run_pipeline_autonomous.py
  dashboard/server/routes.ts
)
echo "== 0. pre-flight: Beelink files must equal the pulled baseline"
for f in "${FILES[@]}"; do
  have=$(ssh $B "md5sum $R/$f" | cut -d' ' -f1)
  [[ "${BASEMD5[$f]}" == "$have" ]] || { echo "ABORT: $f changed on Beelink since baseline"; exit 1; }
done
echo "== 1. backup on Beelink -> $R/backups/$STAMP"
ssh $B "cd $R && mkdir -p backups/$STAMP && for f in ${FILES[*]}; do cp --parents \$f backups/$STAMP/; done && cp dashboard/dist/index.cjs backups/$STAMP/dashboard_dist_index.cjs"
echo "== 2. copy files + new e2e test"
for f in "${FILES[@]}" tests/e2e_token_lifecycle.py; do scp -q "$L/$f" "$B:$R/$f"; done
echo "== 3. checksum verify"
for f in "${FILES[@]}"; do
  want=$(md5sum "$L/$f" | cut -d' ' -f1); have=$(ssh $B "md5sum $R/$f" | cut -d' ' -f1)
  [[ "$want" == "$have" ]] || { echo "ABORT: checksum mismatch $f"; exit 1; }
done
echo "== 4. byte-compile on Beelink python (3.13)"
ssh $B "cd $R && levaintron/bin/python3 -m py_compile ${FILES[0]} ${FILES[1]} ${FILES[2]} ${FILES[3]}"
echo "== 5. rebuild dashboard bundle"
ssh $B "cd $R/dashboard && npm run build 2>&1 | tail -3 && grep -c \"status <> 'cancelled'\" dist/index.cjs"
echo "== 6. restart services (dashboard serves new bundle; daemons re-import parser/bridge)"
ssh -t $B "sudo systemctl restart levaintron-dashboard levaintron-pipeline levaintron-biweekly && sleep 5 && systemctl is-active levaintron-dashboard levaintron-pipeline levaintron-biweekly"
echo "== 7. post-deploy checks"
ssh $B "curl -s 'http://127.0.0.1:5000/api/inventory/tokens?product_id=500101' | grep -o '\"cancelled\":[0-9]*' ; psql \"\$(grep -o 'DEMO_DATABASE_URL=.*' /etc/levaintron/env | cut -d= -f2-)\" -Atc \"select pg_get_constraintdef(oid) from pg_constraint where conname='check_status'\"; sudo journalctl -u levaintron-pipeline --since '-2min' --no-pager | tail -5"
echo "DONE. Rollback: ssh $B 'cd $R && cp -r backups/$STAMP/Application_env backups/$STAMP/tests backups/$STAMP/dashboard . && cp backups/$STAMP/dashboard_dist_index.cjs dashboard/dist/index.cjs && sudo systemctl restart levaintron-dashboard levaintron-pipeline levaintron-biweekly'"
