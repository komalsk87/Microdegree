from __future__ import annotations

import argparse
import asyncio
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from pipeline import PROJECT_DIR, generate_daily_report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate daily shelf anomaly reports.")
    parser.add_argument(
        "--daily-at",
        metavar="HH:MM",
        help="Keep the process running and generate a report daily at this local store time.",
    )
    parser.add_argument("--timezone", default=None, help="IANA timezone (defaults to STORE_TIMEZONE).")
    parser.add_argument("--products", type=Path, default=PROJECT_DIR / "data" / "products.csv")
    parser.add_argument("--inventory", type=Path, default=PROJECT_DIR / "data" / "inventory.csv")
    parser.add_argument("--planogram", type=Path, default=PROJECT_DIR / "data" / "planogram.csv")
    parser.add_argument("--images-dir", type=Path, default=PROJECT_DIR / "data" / "images")
    parser.add_argument("--reports-dir", type=Path, default=PROJECT_DIR / "reports")
    parser.add_argument("--vector-dir", type=Path, default=PROJECT_DIR / "vector_db")
    return parser


async def _generate(args: argparse.Namespace) -> None:
    report = await generate_daily_report(
        products_path=args.products,
        inventory_path=args.inventory,
        planogram_path=args.planogram,
        images_dir=args.images_dir,
        reports_dir=args.reports_dir,
        vector_dir=args.vector_dir,
        timezone_name=args.timezone,
    )
    print(
        f"Generated {report.report_date} report for {report.store_id}: "
        f"{report.total_shelf_restock_alerts} shelf alerts, "
        f"{report.total_reorder_alerts} reorder alerts, "
        f"{report.total_missing_price_tags} missing price tags."
    )
    print(f"Report: {args.reports_dir / report.report_date / 'report.md'}")


def _parse_time(value: str) -> tuple[int, int]:
    try:
        parsed = datetime.strptime(value, "%H:%M")
    except ValueError as error:
        raise argparse.ArgumentTypeError("Use 24-hour HH:MM, for example 08:30.") from error
    return parsed.hour, parsed.minute


async def _run_daily(args: argparse.Namespace, hour: int, minute: int) -> None:
    timezone = ZoneInfo(args.timezone or os.getenv("STORE_TIMEZONE", "Asia/Kolkata"))
    while True:
        now = datetime.now(timezone)
        next_run = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if next_run <= now:
            next_run += timedelta(days=1)
        await asyncio.sleep((next_run - now).total_seconds())
        await _generate(args)


def main() -> None:
    args = _parser().parse_args()
    if args.daily_at:
        hour, minute = _parse_time(args.daily_at)
        asyncio.run(_run_daily(args, hour, minute))
    else:
        asyncio.run(_generate(args))


if __name__ == "__main__":
    main()
