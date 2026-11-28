"""Typer + Rich CLI for TruthGate."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from truthgate.config import TruthGateConfig
from truthgate.core.models import VerificationReport
from truthgate.pipeline import TruthGatePipeline

app = typer.Typer(
    name="truthgate",
    help="TruthGate: Anti-hallucination & freshness-gated verification CLI.",
    no_args_is_help=True,
)
console = Console()


def _render_report(report: VerificationReport) -> None:
    console.print(Panel(Markdown(report.synthesized_answer), title="TruthGate Yanıtı", border_style="green"))

    if report.claims:
        table = Table(title="Atomik İddia Doğrulama Özeti")
        table.add_column("ID", style="cyan", no_wrap=True)
        table.add_column("Durum", no_wrap=True)
        table.add_column("Bağımsız Domainler")
        table.add_column("İddia")
        for c in report.claims:
            color = {"VERIFIED": "green", "CONFLICTING": "yellow", "UNVERIFIED": "red"}.get(c.status, "white")
            table.add_row(
                c.id,
                f"[{color}]{c.status}[/{color}]",
                ", ".join(c.independent_domains) or "-",
                c.text,
            )
        console.print(table)

    if report.rejected_sources:
        rej_table = Table(title=f"Elenen Eski/Tarihsiz Kaynaklar ({len(report.rejected_sources)})")
        rej_table.add_column("Kaynak")
        rej_table.add_column("Neden", style="red")
        for r in report.rejected_sources[:15]:
            rej_table.add_row(r.title or r.url, r.reason)
        console.print(rej_table)

    if report.broken_urls:
        console.print(f"[yellow]Kırık Linkler Elendi:[/yellow] {', '.join(report.broken_urls)}")


@app.command()
def ask(
    question: str = typer.Argument(..., help="Doğrulanmış yanıt üretilecek soru."),
    max_age_days: Optional[int] = typer.Option(None, "--max-age-days", "-d", help="Maksimum kaynak yaşı (gün)."),
    no_citation_audit: bool = typer.Option(False, "--no-citation-audit", help="Canlı HTTP 200 kontrolünü atla."),
) -> None:
    """Güncel kaynaklardan beslenen ve 2+ bağımsız kaynakla doğrulanan yanıt üret."""
    cfg = TruthGateConfig.from_env()
    pipeline = TruthGatePipeline(cfg)
    with console.status("[bold cyan]Güncel kaynaklar taranıyor ve çift doğrulama yapılıyor...[/bold cyan]"):
        report = pipeline.ask(
            question=question,
            max_age_days=max_age_days,
            audit_citations=not no_citation_audit,
        )
    _render_report(report)


@app.command()
def verify(
    text: str = typer.Argument(..., help="Doğrulanacak metin veya taslak yanıt."),
    query: Optional[str] = typer.Option(None, "--query", "-q", help="Arama sorgusu (boşsa metinden üretilir)."),
    max_age_days: Optional[int] = typer.Option(None, "--max-age-days", "-d", help="Maksimum kaynak yaşı (gün)."),
    no_citation_audit: bool = typer.Option(False, "--no-citation-audit", help="Canlı HTTP 200 kontrolünü atla."),
) -> None:
    """Verilen metni atomik iddialara böl, 2+ güncel bağımsız kaynakta doğrula ve halüsinasyonları ayıkla."""
    cfg = TruthGateConfig.from_env()
    pipeline = TruthGatePipeline(cfg)
    with console.status("[bold cyan]İddialar ayrıştırılıyor ve denetleniyor...[/bold cyan]"):
        report = pipeline.verify_text(
            text=text,
            search_query=query,
            max_age_days=max_age_days,
            audit_citations=not no_citation_audit,
        )
    _render_report(report)


@app.command()
def ingest(
    directory: Path = typer.Argument(..., help="İndekslenecek yerel klasör (.pdf, .md, .txt)."),
    max_age_days: Optional[int] = typer.Option(None, "--max-age-days", "-d", help="Maksimum dosya yaşı (gün)."),
    allow_undated: bool = typer.Option(False, "--allow-undated", help="Tarihsiz dosyalara izin ver."),
) -> None:
    """Yerel güncel belgeleri SQLite FTS5 veritabanına indeksle (eski belgeler reddedilir)."""
    cfg = TruthGateConfig.from_env()
    pipeline = TruthGatePipeline(cfg)
    fresh, rejected = pipeline.ingest_docs(
        directory=directory,
        max_age_days=max_age_days,
        allow_undated=allow_undated,
    )
    console.print(f"[green]İndekslenen güncel belge sayısı:[/green] {len(fresh)}")
    console.print(f"[yellow]Elenen eski/tarihsiz belge sayısı:[/yellow] {len(rejected)}")
    for r in rejected:
        console.print(f"  - [red]{r.title}[/red]: {r.reason}")


if __name__ == "__main__":
    app()
