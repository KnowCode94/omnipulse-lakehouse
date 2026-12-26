"""Realistic multi-source synthetic data generator with CDC updates, late arrivals, and injected defects.

Generates 7 upstream source feeds mirroring a real e-commerce + subscription analytics ecosystem:
- customers (with SCD Type 2 loyalty tier / segment / country changes)
- products (catalog snapshot)
- fx_rates (daily USD/EUR/GBP/INR conversion rates)
- orders (checkout API + late arrivals + schema drift column + duplicates + defects)
- order_items (line-item grain + negative price / orphan FK defects)
- payments (multi-currency charges, refunds, chargebacks + fees)
- clickstream (session funnel events + anonymous browsers + PII IPs)
"""

from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd


COUNTRIES = ["US", "GB", "DE", "FR", "IN", "CA", "AU"]
COUNTRY_WEIGHTS = [0.38, 0.14, 0.10, 0.08, 0.14, 0.09, 0.07]
COUNTRY_TO_CURRENCY = {
    "US": "USD",
    "CA": "USD",
    "AU": "USD",
    "GB": "GBP",
    "DE": "EUR",
    "FR": "EUR",
    "IN": "INR",
}
CHANNELS = ["organic_search", "paid_social", "email", "referral", "direct", "affiliate"]
CHANNEL_WEIGHTS = [0.28, 0.22, 0.16, 0.12, 0.14, 0.08]
DEVICES = ["desktop", "mobile_web", "ios_app", "android_app"]
DEVICE_WEIGHTS = [0.36, 0.30, 0.18, 0.16]
SEGMENTS = ["Consumer", "SMB", "Enterprise"]
SEGMENT_WEIGHTS = [0.68, 0.22, 0.10]
TIERS = ["Bronze", "Silver", "Gold", "Platinum"]
CATEGORIES = {
    "Electronics": ["Audio", "Wearables", "Smart Home", "Computing"],
    "Home & Living": ["Lighting", "Kitchen", "Ergonomics", "Decor"],
    "Apparel": ["Outerwear", "Athleisure", "Footwear", "Basics"],
    "Health & Wellness": ["Supplements", "Fitness Gear", "Recovery", "Sleep"],
    "SaaS Add-ons": ["Analytics Pro", "Cloud Sync", "AI Copilot", "Priority Support"],
    "Accessories": ["Bags", "Cables", "Cases", "Desk Gear"],
}
BRANDS = ["OmniCore", "NovaEdge", "Velox", "AuraLab", "Strata", "PulseFit", "Kinetix", "Zenith"]
FIRST_NAMES = [
    "Aarav", "Priya", "Liam", "Emma", "Noah", "Olivia", "Lucas", "Mia", "Ethan", "Sophia",
    "Arjun", "Ananya", "Mateo", "Isabella", "Oliver", "Charlotte", "Rohan", "Kavya", "Leo", "Amelia",
]
LAST_NAMES = [
    "Sharma", "Patel", "Johnson", "Williams", "Brown", "Miller", "Davis", "Garcia", "Wilson", "Anderson",
    "Verma", "Nair", "Taylor", "Thomas", "Moore", "Jackson", "Martin", "Lee", "Reddy", "Gupta",
]
BASE_FX_TO_USD = {"USD": 1.0, "EUR": 1.09, "GBP": 1.27, "INR": 0.012}


def _rand_ts(day: date, rng: random.Random) -> datetime:
    return datetime(
        day.year, day.month, day.day, rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59)
    )


def generate_full_dataset(
    landing_dir: Path,
    seed: int = 42,
    n_customers: int = 1200,
    n_products: int = 120,
    n_orders: int = 6500,
    n_clickstream_events: int = 24000,
    history_days: int = 180,
    dirty_rate: float = 0.025,
    duplicate_rate: float = 0.02,
    late_arrival_rate: float = 0.04,
    anchor_date: date | None = None,
) -> Dict[str, int]:
    rng = random.Random(seed)
    end_date = anchor_date or date.today()
    start_date = end_date - timedelta(days=history_days)
    landing_dir.mkdir(parents=True, exist_ok=True)

    # 1. FX Rates
    fx_rows: List[Dict[str, Any]] = []
    fx_lookup: Dict[tuple, float] = {}
    for d_off in range(history_days + 25):
        cur_day = start_date - timedelta(days=20) + timedelta(days=d_off)
        for cur, base_rate in BASE_FX_TO_USD.items():
            rate = 1.0 if cur == "USD" else round(base_rate * rng.uniform(0.97, 1.03), 6)
            fx_rows.append({"rate_date": cur_day.isoformat(), "currency": cur, "rate_to_usd": rate})
            fx_lookup[(cur_day.isoformat(), cur)] = rate

    # 2. Products
    product_rows: List[Dict[str, Any]] = []
    product_map: Dict[str, Dict[str, Any]] = {}
    cat_list = list(CATEGORIES.keys())
    for i in range(1, n_products + 1):
        pid = f"PROD-{i:04d}"
        cat = rng.choice(cat_list)
        subcat = rng.choice(CATEGORIES[cat])
        brand = rng.choice(BRANDS)
        price = round(rng.uniform(19.0, 899.0) if cat != "Accessories" else rng.uniform(12.0, 129.0), 2)
        cost = round(price * rng.uniform(0.32, 0.68), 2)
        row = {
            "product_id": pid,
            "product_name": f"{brand} {subcat} {i}",
            "category": cat,
            "subcategory": subcat,
            "brand": brand,
            "list_price_usd": price,
            "unit_cost_usd": cost,
            "is_active": rng.random() > 0.06,
            "updated_at": _rand_ts(end_date - timedelta(days=rng.randint(0, 2)), rng).isoformat(),
        }
        product_rows.append(row)
        product_map[pid] = row

    # 3. Customers + SCD Type 2 CDC changes (upgrades / segment moves / country moves)
    customer_rows: List[Dict[str, Any]] = []
    customer_meta: List[Dict[str, Any]] = []
    for i in range(1, n_customers + 1):
        cid = f"CUST-{i:05d}"
        fn = rng.choice(FIRST_NAMES)
        ln = rng.choice(LAST_NAMES)
        signup = start_date + timedelta(days=rng.randint(0, int(history_days * 0.85)))
        country = rng.choices(COUNTRIES, weights=COUNTRY_WEIGHTS, k=1)[0]
        segment = rng.choices(SEGMENTS, weights=SEGMENT_WEIGHTS, k=1)[0]
        tier = rng.choices(TIERS, weights=[0.50, 0.28, 0.16, 0.06], k=1)[0]
        acq_ch = rng.choices(CHANNELS, weights=CHANNEL_WEIGHTS, k=1)[0]
        email = f"{fn.lower()}.{ln.lower()}.{i}@example.com"
        phone = f"+1-555-{rng.randint(100,999)}-{rng.randint(1000,9999)}"
        base_ts = _rand_ts(signup, rng)
        rec = {
            "customer_id": cid,
            "email": email,
            "full_name": f"{fn} {ln}",
            "phone": phone,
            "country": country,
            "segment": segment,
            "loyalty_tier": tier,
            "acquisition_channel": acq_ch,
            "signup_date": signup.isoformat(),
            "updated_at": base_ts.isoformat(),
        }
        customer_rows.append(rec)
        customer_meta.append({"customer_id": cid, "signup": signup, "country": country, "channel": acq_ch})

        # Simulate ~30% of customers experiencing an SCD Type 2 change (loyalty tier / segment upgrade)
        if rng.random() < 0.30 and (end_date - signup).days > 14:
            change_day = signup + timedelta(days=rng.randint(7, max(8, (end_date - signup).days - 2)))
            new_tier = TIERS[min(len(TIERS) - 1, TIERS.index(tier) + 1)]
            new_segment = segment if rng.random() < 0.7 else rng.choice(SEGMENTS)
            changed = dict(rec)
            changed["loyalty_tier"] = new_tier
            changed["segment"] = new_segment
            changed["updated_at"] = _rand_ts(change_day, rng).isoformat()
            customer_rows.append(changed)

    # 4. Orders, Order Items & Payments
    order_rows: List[Dict[str, Any]] = []
    item_rows: List[Dict[str, Any]] = []
    payment_rows: List[Dict[str, Any]] = []
    item_seq = 1
    pay_seq = 1
    order_ids_valid: List[str] = []
    prod_ids = list(product_map.keys())
    promo_choices = [None, None, None, None, "WELCOME10", "VIP15", "SAVE20", "HOLIDAY25"]

    for i in range(1, n_orders + 1):
        oid = f"ORD-{i:06d}"
        cmeta = rng.choice(customer_meta)
        min_order_day = cmeta["signup"]
        day_span = max(0, (end_date - min_order_day).days)
        order_day = min_order_day + timedelta(days=rng.randint(0, day_span))
        order_ts = _rand_ts(order_day, rng)
        # Simulate late-arriving updates
        if rng.random() < late_arrival_rate:
            updated_ts = order_ts + timedelta(days=rng.randint(3, 12))
        else:
            updated_ts = order_ts + timedelta(minutes=rng.randint(1, 240))

        currency = COUNTRY_TO_CURRENCY[cmeta["country"]]
        rate_to_usd = fx_lookup.get((order_day.isoformat(), currency), BASE_FX_TO_USD[currency])
        channel = cmeta["channel"] if rng.random() < 0.55 else rng.choices(CHANNELS, weights=CHANNEL_WEIGHTS, k=1)[0]
        device = rng.choices(DEVICES, weights=DEVICE_WEIGHTS, k=1)[0]
        status = rng.choices(["completed", "returned", "cancelled", "pending"], weights=[0.84, 0.07, 0.06, 0.03], k=1)[0]
        promo = rng.choice(promo_choices)
        discount_pct = {"WELCOME10": 10.0, "VIP15": 15.0, "SAVE20": 20.0, "HOLIDAY25": 25.0}.get(promo, 0.0)

        order_rec: Dict[str, Any] = {
            "order_id": oid,
            "customer_id": cmeta["customer_id"],
            "order_timestamp": order_ts.isoformat(),
            "updated_at": updated_ts.isoformat(),
            "status": status,
            "channel": channel,
            "currency": currency,
            "shipping_country": cmeta["country"],
            "device_type": device,
            "promo_code": promo,
            "discount_pct": discount_pct,
        }
        # Deliberate subtle schema drift on ~5% of orders (upstream added `checkout_experiment_v2`)
        if rng.random() < 0.05:
            order_rec["checkout_experiment_v2"] = rng.choice(["control", "one_click_v2"])

        order_rows.append(order_rec)
        order_ids_valid.append(oid)

        # 1-4 items per order
        n_items = rng.choices([1, 2, 3, 4], weights=[0.48, 0.30, 0.14, 0.08], k=1)[0]
        order_gross_local = 0.0
        for _ in range(n_items):
            pid = rng.choice(prod_ids)
            qty = rng.choices([1, 2, 3, 5], weights=[0.66, 0.22, 0.09, 0.03], k=1)[0]
            price_usd = product_map[pid]["list_price_usd"]
            unit_price_local = round(price_usd / rate_to_usd, 2)
            gross_line = unit_price_local * qty
            line_disc_local = round(gross_line * (discount_pct / 100.0), 2)
            item_rows.append(
                {
                    "order_item_id": f"ITEM-{item_seq:07d}",
                    "order_id": oid,
                    "product_id": pid,
                    "quantity": qty,
                    "unit_price_local": unit_price_local,
                    "line_discount_local": line_disc_local,
                    "updated_at": updated_ts.isoformat(),
                }
            )
            order_gross_local += max(0.0, gross_line - line_disc_local)
            item_seq += 1

        # Payment record (charge + optional refund/chargeback)
        if status != "cancelled":
            method = (
                "upi"
                if currency == "INR" and rng.random() < 0.55
                else rng.choice(["credit_card", "debit_card", "paypal", "apple_pay", "bank_transfer"])
            )
            fee_local = round(order_gross_local * 0.026 + (0.30 / rate_to_usd), 2)
            payment_rows.append(
                {
                    "payment_id": f"PAY-{pay_seq:07d}",
                    "order_id": oid,
                    "payment_timestamp": (order_ts + timedelta(minutes=rng.randint(0, 10))).isoformat(),
                    "payment_method": method,
                    "payment_type": "charge",
                    "currency": currency,
                    "amount_local": round(order_gross_local, 2),
                    "processing_fee_local": fee_local,
                    "payment_status": "settled" if status in ("completed", "returned") else "pending",
                }
            )
            pay_seq += 1
            if status == "returned":
                payment_rows.append(
                    {
                        "payment_id": f"PAY-{pay_seq:07d}",
                        "order_id": oid,
                        "payment_timestamp": (order_ts + timedelta(days=rng.randint(2, 14))).isoformat(),
                        "payment_method": method,
                        "payment_type": "chargeback" if rng.random() < 0.12 else "refund",
                        "currency": currency,
                        "amount_local": round(order_gross_local, 2),
                        "processing_fee_local": 0.0,
                        "payment_status": "settled",
                    }
                )
                pay_seq += 1

    # 5. Clickstream funnel sessions
    click_rows: List[Dict[str, Any]] = []
    evt_seq = 1
    while evt_seq <= n_clickstream_events:
        sid = f"SES-{evt_seq:07d}"
        cmeta = rng.choice(customer_meta) if rng.random() < 0.65 else None
        s_day = (
            cmeta["signup"] + timedelta(days=rng.randint(0, max(0, (end_date - cmeta["signup"]).days)))
            if cmeta
            else start_date + timedelta(days=rng.randint(0, history_days))
        )
        s_ts = _rand_ts(s_day, rng)
        ch = cmeta["channel"] if cmeta else rng.choices(CHANNELS, weights=CHANNEL_WEIGHTS, k=1)[0]
        dev = rng.choices(DEVICES, weights=DEVICE_WEIGHTS, k=1)[0]
        ip = f"{rng.randint(11,223)}.{rng.randint(0,255)}.{rng.randint(0,255)}.{rng.randint(1,254)}"
        funnel_depth = rng.choices([1, 2, 3, 4, 5], weights=[0.30, 0.30, 0.20, 0.12, 0.08], k=1)[0]
        steps = ["page_view", "product_view", "add_to_cart", "checkout_start", "purchase"][:funnel_depth]
        for idx, ev_type in enumerate(steps):
            if evt_seq > n_clickstream_events:
                break
            click_rows.append(
                {
                    "event_id": f"EVT-{evt_seq:08d}",
                    "session_id": sid,
                    "customer_id": cmeta["customer_id"] if cmeta else None,
                    "event_timestamp": (s_ts + timedelta(seconds=idx * rng.randint(15, 180))).isoformat(),
                    "event_type": ev_type,
                    "channel": ch,
                    "device_type": dev,
                    "product_id": rng.choice(prod_ids) if idx >= 1 else None,
                    "ip_address": ip,
                }
            )
            evt_seq += 1

    # 6. Deliberately inject realistic dirty data & duplicates so DQ Gate & Quarantine prove their value!
    _inject_defects(order_rows, item_rows, customer_rows, payment_rows, click_rows, dirty_rate, duplicate_rate, rng)

    # Write raw landing files (mixed realistic formats: JSONL for events/APIs, CSV for snapshots)
    _write_jsonl(landing_dir / "orders.jsonl", order_rows)
    _write_csv(landing_dir / "order_items.csv", item_rows)
    _write_jsonl(landing_dir / "customers.jsonl", customer_rows)
    _write_csv(landing_dir / "products.csv", product_rows)
    _write_jsonl(landing_dir / "payments.jsonl", payment_rows)
    _write_jsonl(landing_dir / "clickstream.jsonl", click_rows)
    _write_csv(landing_dir / "fx_rates.csv", fx_rows)

    return {
        "customers": len(customer_rows),
        "products": len(product_rows),
        "fx_rates": len(fx_rows),
        "orders": len(order_rows),
        "order_items": len(item_rows),
        "payments": len(payment_rows),
        "clickstream": len(click_rows),
    }


def _inject_defects(
    order_rows: List[Dict[str, Any]],
    item_rows: List[Dict[str, Any]],
    customer_rows: List[Dict[str, Any]],
    payment_rows: List[Dict[str, Any]],
    click_rows: List[Dict[str, Any]],
    dirty_rate: float,
    duplicate_rate: float,
    rng: random.Random,
) -> None:
    # Duplicates (simulate at-least-once CDC delivery)
    for rows in (order_rows, customer_rows, payment_rows, click_rows):
        n_dups = max(1, int(len(rows) * duplicate_rate))
        for _ in range(n_dups):
            dup = dict(rng.choice(rows))
            rows.append(dup)

    # Dirty orders (bad status, null customer_id, huge discount, bad timestamp)
    n_bad_orders = max(3, int(len(order_rows) * dirty_rate))
    for k in range(n_bad_orders):
        bad_id = f"ORD-99{k:04d}"
        defect = k % 4
        rec = {
            "order_id": bad_id,
            "customer_id": None if defect == 0 else "CUST-00001",
            "order_timestamp": "NOT_A_TIMESTAMP" if defect == 1 else datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
            "status": "mystery_status" if defect == 2 else "completed",
            "channel": "direct",
            "currency": "USD",
            "shipping_country": "US",
            "device_type": "desktop",
            "promo_code": "BADPROMO" if defect == 3 else None,
            "discount_pct": 125.0 if defect == 3 else 0.0,
        }
        order_rows.append(rec)

    # Dirty order items (negative price, zero qty, orphan order_id)
    n_bad_items = max(3, int(len(item_rows) * dirty_rate * 0.6))
    for k in range(n_bad_items):
        defect = k % 3
        item_rows.append(
            {
                "order_item_id": f"ITEM-99{k:05d}",
                "order_id": "ORD-888888" if defect == 2 else order_rows[0]["order_id"],
                "product_id": "PROD-0001",
                "quantity": 0 if defect == 1 else 2,
                "unit_price_local": -49.99 if defect == 0 else 25.0,
                "line_discount_local": 0.0,
                "updated_at": datetime.now().isoformat(),
            }
        )

    # Dirty customers (malformed email, invalid loyalty tier)
    n_bad_cust = max(2, int(len(customer_rows) * dirty_rate * 0.5))
    for k in range(n_bad_cust):
        customer_rows.append(
            {
                "customer_id": f"CUST-99{k:03d}",
                "email": "invalid-email-no-at" if k % 2 == 0 else f"bad{k}@example.com",
                "full_name": f"Corrupt User {k}",
                "phone": None,
                "country": "US",
                "segment": "Consumer",
                "loyalty_tier": "DiamondX" if k % 2 == 1 else "Bronze",
                "acquisition_channel": "direct",
                "signup_date": date.today().isoformat(),
                "updated_at": datetime.now().isoformat(),
            }
        )

    # Dirty payments (negative amount, invalid currency)
    n_bad_pay = max(2, int(len(payment_rows) * dirty_rate * 0.4))
    for k in range(n_bad_pay):
        payment_rows.append(
            {
                "payment_id": f"PAY-99{k:05d}",
                "order_id": order_rows[0]["order_id"],
                "payment_timestamp": datetime.now().isoformat(),
                "payment_method": "credit_card",
                "payment_type": "charge",
                "currency": "XYZ" if k % 2 == 1 else "USD",
                "amount_local": -120.0 if k % 2 == 0 else 50.0,
                "processing_fee_local": 1.0,
                "payment_status": "settled",
            }
        )

    # Dirty clickstream (invalid event type)
    n_bad_click = max(2, int(len(click_rows) * dirty_rate * 0.25))
    for k in range(n_bad_click):
        click_rows.append(
            {
                "event_id": f"EVT-99{k:06d}",
                "session_id": f"SES-BAD-{k}",
                "customer_id": None,
                "event_timestamp": datetime.now().isoformat(),
                "event_type": "corrupt_click",
                "channel": "direct",
                "device_type": "desktop",
                "product_id": None,
                "ip_address": "10.0.0.1",
            }
        )


def append_incremental_batch(landing_dir: Path, seed: int = 999) -> Dict[str, int]:
    """Simulates a daily incremental CDC drop including a loyalty tier upgrade and new orders."""
    rng = random.Random(seed)
    today = date.today()
    now_ts = datetime.now().isoformat()

    new_orders: List[Dict[str, Any]] = []
    new_items: List[Dict[str, Any]] = []
    new_payments: List[Dict[str, Any]] = []
    for i in range(1, 26):
        oid = f"ORD-7{seed % 90 + 10}{i:03d}"
        cid = f"CUST-{rng.randint(1, 100):05d}"
        new_orders.append(
            {
                "order_id": oid,
                "customer_id": cid,
                "order_timestamp": now_ts,
                "updated_at": now_ts,
                "status": "completed",
                "channel": rng.choice(CHANNELS),
                "currency": "USD",
                "shipping_country": "US",
                "device_type": rng.choice(DEVICES),
                "promo_code": None,
                "discount_pct": 0.0,
            }
        )
        amt = round(rng.uniform(49.0, 299.0), 2)
        new_items.append(
            {
                "order_item_id": f"ITEM-7{seed % 90 + 10}{i:04d}",
                "order_id": oid,
                "product_id": f"PROD-{rng.randint(1, 20):04d}",
                "quantity": 1,
                "unit_price_local": amt,
                "line_discount_local": 0.0,
                "updated_at": now_ts,
            }
        )
        new_payments.append(
            {
                "payment_id": f"PAY-7{seed % 90 + 10}{i:04d}",
                "order_id": oid,
                "payment_timestamp": now_ts,
                "payment_method": "credit_card",
                "payment_type": "charge",
                "currency": "USD",
                "amount_local": amt,
                "processing_fee_local": round(amt * 0.026 + 0.30, 2),
                "payment_status": "settled",
            }
        )

    # Emit one SCD Type 2 upgrade for CUST-00001
    upgrade_cust = [
        {
            "customer_id": "CUST-00001",
            "email": "upgraded.vip.1@example.com",
            "full_name": "VIP Upgraded Customer",
            "phone": "+1-555-999-0001",
            "country": "US",
            "segment": "Enterprise",
            "loyalty_tier": "Platinum",
            "acquisition_channel": "organic_search",
            "signup_date": (today - timedelta(days=90)).isoformat(),
            "updated_at": now_ts,
        }
    ]

    _append_jsonl(landing_dir / "orders.jsonl", new_orders)
    _append_csv(landing_dir / "order_items.csv", new_items)
    _append_jsonl(landing_dir / "payments.jsonl", new_payments)
    _append_jsonl(landing_dir / "customers.jsonl", upgrade_cust)
    return {
        "orders": len(new_orders),
        "order_items": len(new_items),
        "payments": len(new_payments),
        "customer_upgrades": len(upgrade_cust),
    }


def _write_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")


def _append_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    with open(path, "a", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")


def _write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    pd.DataFrame(rows).to_csv(path, index=False)


def _append_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    pd.DataFrame(rows).to_csv(path, mode="a", header=not path.exists(), index=False)
