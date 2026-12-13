#!/usr/bin/env python3
"""
One-off migration: replace 500110's deterministic token_ids with canonical
UUID v4 strings (Beelink convention — matches existing 500109 tokens).

Idempotent: skips tokens whose IDs don't match the '500110_hub_' prefix
(i.e. already migrated UUIDs are left alone).
"""
import os
import sys
import uuid
import psycopg2

DB_URL = os.environ.get(
    "DEMO_DATABASE_URL",
    "postgresql://postgres:CHANGE_ME@localhost:5432/levaintron_demo",
)


def main():
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    cur.execute(
        """
        SELECT token_id, arrival_date FROM product_tokens
        WHERE product_id = '500110'
        ORDER BY arrival_date, token_id
        """
    )
    rows = cur.fetchall()
    if not rows:
        print("No 500110 tokens in product_tokens — nothing to migrate.")
        return 0

    targets = [(tid, arr) for tid, arr in rows if tid.startswith("500110_hub_")]
    if not targets:
        print(f"All {len(rows)} tokens already non-deterministic. Nothing to migrate.")
        return 0

    print(f"Found {len(rows)} 500110 tokens; {len(targets)} are deterministic.")
    pairs = [(str(uuid.uuid4()), old, arr) for old, arr in targets]

    print("\nPreview (first 5):")
    for new_id, old_id, arr in pairs[:5]:
        print(f"  {arr}  {old_id}  ->  {new_id}")
    print(f"  ... ({len(pairs)} total)")

    confirm = input("\nType 'YES' to apply (anything else cancels): ").strip().upper()
    if confirm != "YES":
        print("Cancelled — no changes written.")
        return 1

    try:
        for new_id, old_id, _ in pairs:
            cur.execute(
                "UPDATE product_tokens SET token_id = %s, updated_at = NOW() "
                "WHERE token_id = %s",
                (new_id, old_id),
            )
        conn.commit()
        print(f"\n✓ Updated {len(pairs)} rows in one transaction.")
    except Exception as e:
        conn.rollback()
        print(f"\n✗ Migration failed and rolled back: {e}")
        return 1

    cur.execute(
        """
        SELECT token_id, arrival_date FROM product_tokens
        WHERE product_id = '500110'
        ORDER BY arrival_date, token_id
        LIMIT 5
        """
    )
    print("\nVerification — first 5 tokens after migration:")
    for tid, arr in cur.fetchall():
        print(f"  {arr}  {tid}")

    cur.close()
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
