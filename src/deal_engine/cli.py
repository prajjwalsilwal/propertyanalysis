from __future__ import annotations

import asyncio
import json
from pathlib import Path

import typer

from deal_engine.http_client import build_client
from deal_engine.ingest import ingest_market
from deal_engine.logging import configure_logging
from deal_engine.report import build_report, render_report_text, write_report

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.callback()
def _main() -> None:
    configure_logging()


@app.command("ingest")
def ingest_cmd(
    market: str = typer.Option(..., "--market", help="Market id from config/markets/*.yaml"),
    all_adapters: bool = typer.Option(False, "--all", help="Run every registered adapter"),
) -> None:
    _ = all_adapters
    summary = asyncio.run(ingest_market(market))
    typer.echo(summary.as_dict())


@app.command("report")
def report_cmd(
    market: str = typer.Option(..., "--market"),
    out: Path = typer.Option(..., "--out"),
) -> None:
    payload = asyncio.run(build_report(market))
    write_report(payload, out)
    typer.echo(render_report_text(payload))
    typer.echo(str(out))


@app.command("analyze")
def analyze_cmd(
    address: str = typer.Argument(..., help="Subject street address"),
    units: int | None = typer.Option(None, "--units"),
    year: int | None = typer.Option(None, "--year"),
    price: str | None = typer.Option(None, "--price"),
) -> None:
    from deal_engine.analysis.runner import run_analysis
    from deal_engine.analysis.store import create_analysis

    rec = create_analysis(address=address, units=units, year_built=year, asking_price=price)
    rec = asyncio.run(run_analysis(rec.analysis_id))
    if rec.result and rec.result.get("readout"):
        typer.echo(rec.result["readout"]["text"])
    typer.echo(json.dumps({"analysis_id": rec.analysis_id, "status": rec.status.value}))


@app.command("doctor")
def doctor_cmd() -> None:
    asyncio.run(_doctor())


async def _doctor() -> None:
    from deal_engine.adapters import create_adapters
    from deal_engine.geo.resolver import smoke_test as geo_smoke

    client = build_client()
    try:
        geo = await geo_smoke(client)
        typer.echo(f"census_geocoder\t{geo.status}\t{geo.detail}")
        for adapter in create_adapters(client):
            result = await adapter.smoke_test()
            typer.echo(f"{adapter.code}\t{result.status}\t{result.detail}")
    finally:
        await client.aclose()


def main() -> None:
    app()


if __name__ == "__main__":
    main()
