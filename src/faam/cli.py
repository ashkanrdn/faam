"""FAAM CLI - AI conversation aggregator."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from faam.models import Conversation, Source
from faam.parsers import PARSERS
from faam.exporters.markdown import MarkdownExporter
from faam.state import load_state, save_state, is_file_processed, mark_file_processed

app = typer.Typer(
    name="faam",
    help="AI conversation aggregator. Ingest, categorize, and export conversations from ChatGPT, Claude, and more.",
)
console = Console()

DEFAULT_BASE = Path.cwd()
DEFAULT_INBOX = DEFAULT_BASE / "inbox"
DEFAULT_OUTPUT = DEFAULT_BASE / "output"


def _discover_files(inbox: Path) -> list[tuple[str, Path]]:
    """Walk inbox subdirectories and return (source_name, file_path) pairs."""
    files = []
    for source_dir in sorted(inbox.iterdir()):
        if not source_dir.is_dir():
            continue
        source_name = source_dir.name
        if source_name not in PARSERS:
            continue
        for f in sorted(source_dir.rglob("*")):
            if f.is_file():
                files.append((source_name, f))
    return files


@app.command()
def ingest(
    inbox: Path = typer.Option(DEFAULT_INBOX, "--inbox", "-i", help="Inbox directory with source subfolders"),
    output: Path = typer.Option(DEFAULT_OUTPUT, "--output", "-o", help="Output directory for processed data"),
    force: bool = typer.Option(False, "--force", "-f", help="Re-process already processed files"),
) -> None:
    """Ingest exported files from inbox/, parse them, and store as normalized JSON."""
    if not inbox.exists():
        console.print(f"[red]Inbox directory not found: {inbox}[/red]")
        raise typer.Exit(1)

    state = load_state(inbox.parent)
    files = _discover_files(inbox)

    if not files:
        console.print("[yellow]No files found in inbox/. Drop exports into inbox/<source>/ folders.[/yellow]")
        console.print(f"  Supported sources: {', '.join(PARSERS.keys())}")
        raise typer.Exit(0)

    all_conversations: list[Conversation] = []
    processed_count = 0
    skipped_count = 0

    for source_name, file_path in files:
        if not force and is_file_processed(state, file_path):
            skipped_count += 1
            continue

        parser = PARSERS[source_name]()
        if not parser.can_parse(file_path):
            continue

        try:
            conversations = parser.parse_file(file_path)
            all_conversations.extend(conversations)
            mark_file_processed(state, file_path)
            processed_count += 1
            console.print(f"  [green]Parsed[/green] {file_path.name}: {len(conversations)} conversations")
        except Exception as e:
            console.print(f"  [red]Error[/red] parsing {file_path.name}: {e}")

    # Save parsed conversations as intermediate JSON
    store_dir = output / ".store"
    store_dir.mkdir(parents=True, exist_ok=True)

    for conv in all_conversations:
        conv_path = store_dir / f"{conv.id}.json"
        conv_path.write_text(conv.model_dump_json(indent=2), encoding="utf-8")

    save_state(inbox.parent, state)

    console.print(f"\n[bold]Ingested {len(all_conversations)} conversations from {processed_count} files[/bold]")
    if skipped_count:
        console.print(f"  ({skipped_count} files skipped - already processed. Use --force to re-process)")


@app.command()
def categorize(
    output: Path = typer.Option(DEFAULT_OUTPUT, "--output", "-o", help="Output directory"),
    model: str = typer.Option("ollama/llama3.2", "--model", "-m", help="LiteLLM model string for categorization"),
) -> None:
    """Run LLM categorization on uncategorized conversations."""
    from faam.processors.categorizer import Categorizer

    store_dir = output / ".store"
    if not store_dir.exists():
        console.print("[yellow]No ingested conversations found. Run `faam ingest` first.[/yellow]")
        raise typer.Exit(1)

    categorizer = Categorizer(model=model)
    conv_files = list(store_dir.glob("*.json"))
    categorized = 0

    with console.status("[bold blue]Categorizing conversations...") as status:
        for conv_path in conv_files:
            conv = Conversation.model_validate_json(conv_path.read_text(encoding="utf-8"))

            if conv.metadata.category:
                continue

            try:
                status.update(f"[bold blue]Categorizing: {conv.title[:50]}...")
                result = categorizer.categorize(conv)
                conv.metadata.category = result.category
                conv.metadata.tags = result.tags
                conv_path.write_text(conv.model_dump_json(indent=2), encoding="utf-8")
                categorized += 1
                console.print(f"  [green]{conv.title[:50]}[/green] → {result.category} [{', '.join(result.tags[:3])}]")
            except Exception as e:
                console.print(f"  [red]Failed[/red] {conv.title[:50]}: {e}")

    console.print(f"\n[bold]Categorized {categorized} conversations[/bold]")


@app.command()
def export(
    output: Path = typer.Option(DEFAULT_OUTPUT, "--output", "-o", help="Output directory"),
) -> None:
    """Generate organized markdown files from processed conversations."""
    store_dir = output / ".store"
    if not store_dir.exists():
        console.print("[yellow]No processed conversations found. Run `faam ingest` first.[/yellow]")
        raise typer.Exit(1)

    conversations = []
    for conv_path in store_dir.glob("*.json"):
        conv = Conversation.model_validate_json(conv_path.read_text(encoding="utf-8"))
        conversations.append(conv)

    exporter = MarkdownExporter(output)
    created_files = exporter.export(conversations)

    console.print(f"\n[bold]Exported {len(conversations)} conversations → {len(created_files)} markdown files[/bold]")
    console.print(f"  by-source/  by-date/  by-topic/")


@app.command()
def pipeline(
    inbox: Path = typer.Option(DEFAULT_INBOX, "--inbox", "-i", help="Inbox directory"),
    output: Path = typer.Option(DEFAULT_OUTPUT, "--output", "-o", help="Output directory"),
    model: str = typer.Option("", "--model", "-m", help="LiteLLM model string (skip categorization if empty)"),
    force: bool = typer.Option(False, "--force", "-f", help="Re-process already processed files"),
) -> None:
    """Run full pipeline: ingest → categorize → export."""
    from faam.processors.categorizer import Categorizer

    console.rule("[bold]FAAM Pipeline")

    # 1. Ingest
    console.print("\n[bold cyan]Step 1: Ingest[/bold cyan]")
    state = load_state(inbox.parent)
    files = _discover_files(inbox)
    all_conversations: list[Conversation] = []

    for source_name, file_path in files:
        if not force and is_file_processed(state, file_path):
            continue
        parser = PARSERS[source_name]()
        if not parser.can_parse(file_path):
            continue
        try:
            conversations = parser.parse_file(file_path)
            all_conversations.extend(conversations)
            mark_file_processed(state, file_path)
            console.print(f"  [green]Parsed[/green] {file_path.name}: {len(conversations)} conversations")
        except Exception as e:
            console.print(f"  [red]Error[/red] {file_path.name}: {e}")

    store_dir = output / ".store"
    store_dir.mkdir(parents=True, exist_ok=True)
    for conv in all_conversations:
        (store_dir / f"{conv.id}.json").write_text(conv.model_dump_json(indent=2), encoding="utf-8")
    save_state(inbox.parent, state)
    console.print(f"  Ingested {len(all_conversations)} conversations")

    # 2. Categorize (optional)
    if model:
        console.print("\n[bold cyan]Step 2: Categorize[/bold cyan]")
        categorizer = Categorizer(model=model)
        for conv_path in store_dir.glob("*.json"):
            conv = Conversation.model_validate_json(conv_path.read_text(encoding="utf-8"))
            if conv.metadata.category:
                continue
            try:
                result = categorizer.categorize(conv)
                conv.metadata.category = result.category
                conv.metadata.tags = result.tags
                conv_path.write_text(conv.model_dump_json(indent=2), encoding="utf-8")
                console.print(f"  [green]{conv.title[:50]}[/green] → {result.category}")
            except Exception as e:
                console.print(f"  [red]Failed[/red] {conv.title[:50]}: {e}")
    else:
        console.print("\n[dim]Step 2: Categorize (skipped - no model specified)[/dim]")

    # 3. Export
    console.print("\n[bold cyan]Step 3: Export[/bold cyan]")
    conversations = []
    for conv_path in store_dir.glob("*.json"):
        conv = Conversation.model_validate_json(conv_path.read_text(encoding="utf-8"))
        conversations.append(conv)

    exporter = MarkdownExporter(output)
    created = exporter.export(conversations)
    console.print(f"  Exported {len(conversations)} conversations → {len(created)} files")

    console.rule("[bold green]Done")


@app.command()
def stats(
    output: Path = typer.Option(DEFAULT_OUTPUT, "--output", "-o", help="Output directory"),
) -> None:
    """Show summary statistics across all processed conversations."""
    store_dir = output / ".store"
    if not store_dir.exists():
        console.print("[yellow]No data. Run `faam ingest` first.[/yellow]")
        raise typer.Exit(1)

    conversations = []
    for conv_path in store_dir.glob("*.json"):
        conv = Conversation.model_validate_json(conv_path.read_text(encoding="utf-8"))
        conversations.append(conv)

    if not conversations:
        console.print("[yellow]No conversations found.[/yellow]")
        raise typer.Exit(0)

    # Summary table
    table = Table(title="FAAM - Conversation Stats")
    table.add_column("Source", style="cyan")
    table.add_column("Conversations", justify="right")
    table.add_column("Messages", justify="right")
    table.add_column("Categorized", justify="right")

    by_source: dict[str, list[Conversation]] = {}
    for conv in conversations:
        by_source.setdefault(conv.source.value, []).append(conv)

    total_convs = 0
    total_msgs = 0
    total_cats = 0

    for source, convs in sorted(by_source.items()):
        n_msgs = sum(c.message_count for c in convs)
        n_cats = sum(1 for c in convs if c.metadata.category)
        table.add_row(source, str(len(convs)), str(n_msgs), f"{n_cats}/{len(convs)}")
        total_convs += len(convs)
        total_msgs += n_msgs
        total_cats += n_cats

    table.add_section()
    table.add_row("[bold]Total[/bold]", f"[bold]{total_convs}[/bold]", f"[bold]{total_msgs}[/bold]", f"[bold]{total_cats}/{total_convs}[/bold]")

    console.print(table)

    # Category breakdown
    if total_cats > 0:
        console.print()
        cat_table = Table(title="By Category")
        cat_table.add_column("Category", style="green")
        cat_table.add_column("Count", justify="right")

        by_cat: dict[str, int] = {}
        for conv in conversations:
            if conv.metadata.category:
                by_cat[conv.metadata.category] = by_cat.get(conv.metadata.category, 0) + 1

        for cat, count in sorted(by_cat.items(), key=lambda x: x[1], reverse=True):
            cat_table.add_row(cat, str(count))

        console.print(cat_table)


if __name__ == "__main__":
    app()
