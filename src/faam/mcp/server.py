"""faam MCP server.

Exposes wiki operations as MCP tools so any MCP-compatible agent can call them.

Usage::

    faam-mcp --wiki-dir /path/to/wiki [--model claude-sonnet-4-6] [--watch]
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from ..config import WikiConfig
from ..wiki import WikiMemory


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="faam-mcp",
        description="faam MCP server — exposes wiki memory operations as MCP tools.",
    )
    parser.add_argument("--wiki-dir", required=True, help="Path to the wiki directory.")
    parser.add_argument(
        "--model", default="claude-sonnet-4-6", help="Claude model for synthesis."
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Enable file-system watcher for auto-ingest (requires --watch-dir).",
    )
    parser.add_argument("--watch-dir", default=None, help="Directory to watch for new sources.")
    parser.add_argument(
        "--answer-back",
        action="store_true",
        help="Write successful query answers back to the wiki.",
    )
    args = parser.parse_args()

    config = WikiConfig(
        wiki_dir=args.wiki_dir,
        model=args.model,
        auto_watch=False,  # We manage the watcher manually below
        watch_dir=args.watch_dir,
        answer_back=args.answer_back,
    )
    wiki = WikiMemory(config)

    if args.watch:
        if not args.watch_dir:
            print(
                "Error: --watch requires --watch-dir to be set.",
                file=sys.stderr,
            )
            sys.exit(1)
        wiki.start_watching()

    server = _FaamMCPServer(wiki)
    try:
        server.run()
    finally:
        wiki.stop_watching()


class _FaamMCPServer:
    """Minimal MCP server over stdio.

    Implements the MCP JSON-RPC 2.0 protocol for tool calls.
    Reads newline-delimited JSON from stdin, writes responses to stdout.
    """

    TOOLS = [
        {
            "name": "ingest_source",
            "description": (
                "Ingest a new source document into the wiki memory. "
                "Reads the source, synthesises key information, and integrates it "
                "into the persistent wiki — creating and updating pages."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "source_path": {
                        "type": "string",
                        "description": "Absolute path to the file to ingest.",
                    },
                    "source_id": {
                        "type": "string",
                        "description": "Optional stable ID for this source. Auto-generated if omitted.",
                    },
                    "dry_run": {
                        "type": "boolean",
                        "default": False,
                        "description": "If true, return the plan without writing.",
                    },
                    "metadata": {
                        "type": "object",
                        "description": "Optional key-value tags to attach to generated pages.",
                    },
                },
                "required": ["source_path"],
            },
        },
        {
            "name": "query_wiki",
            "description": (
                "Ask a question and get an answer synthesised from the wiki. "
                "Use this to recall information previously ingested."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "scope": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional list of page slugs to restrict search to.",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Max pages to consult.",
                    },
                },
                "required": ["question"],
            },
        },
        {
            "name": "get_context",
            "description": (
                "Get a prompt-injectable context block from the wiki for a given query. "
                "No LLM call is made — returns relevant wiki pages as structured text. "
                "Use this to inject synthesised knowledge into your own prompts."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "max_tokens": {"type": "integer"},
                    "format": {
                        "type": "string",
                        "enum": ["xml", "markdown", "plain"],
                        "default": "xml",
                    },
                    "include_pages": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Page slugs to force-include regardless of relevance.",
                    },
                },
                "required": ["query"],
            },
        },
        {
            "name": "lint_wiki",
            "description": (
                "Run a health check over the wiki to find broken links, stale references, "
                "contradictions, and structural issues."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "pages": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Slugs to lint. Omit to lint all pages.",
                    },
                    "fix": {
                        "type": "boolean",
                        "default": False,
                        "description": "If true, auto-apply non-destructive fixes.",
                    },
                },
            },
        },
        {
            "name": "list_pages",
            "description": "List all pages currently in the wiki with their titles, types, and tags.",
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": "get_page",
            "description": "Read the full content of a specific wiki page by slug.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "slug": {"type": "string", "description": "Page slug, e.g. concepts/foo-bar"}
                },
                "required": ["slug"],
            },
        },
        {
            "name": "wiki_stats",
            "description": "Return summary statistics about the wiki (page count, source count, etc.).",
            "inputSchema": {"type": "object", "properties": {}},
        },
    ]

    def __init__(self, wiki: WikiMemory) -> None:
        self._wiki = wiki

    def run(self) -> None:
        """Read JSON-RPC messages from stdin and write responses to stdout."""
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                self._write_error(None, -32700, "Parse error")
                continue

            msg_id = msg.get("id")
            method = msg.get("method", "")

            if method == "initialize":
                self._write_result(msg_id, {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "faam", "version": "0.1.0"},
                })
            elif method == "tools/list":
                self._write_result(msg_id, {"tools": self.TOOLS})
            elif method == "tools/call":
                params = msg.get("params", {})
                tool_name = params.get("name", "")
                arguments = params.get("arguments", {})
                try:
                    content = self._dispatch(tool_name, arguments)
                    self._write_result(msg_id, {
                        "content": [{"type": "text", "text": content}],
                        "isError": False,
                    })
                except Exception as exc:
                    self._write_result(msg_id, {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    })
            elif method == "notifications/initialized":
                pass  # No response needed
            else:
                self._write_error(msg_id, -32601, f"Method not found: {method}")

    def _dispatch(self, tool_name: str, args: dict[str, Any]) -> str:
        if tool_name == "ingest_source":
            result = self._wiki.ingest(
                args["source_path"],
                source_id=args.get("source_id"),
                metadata=args.get("metadata"),
                dry_run=bool(args.get("dry_run", False)),
            )
            return json.dumps({
                "source_id": result.source_id,
                "pages_created": result.pages_created,
                "pages_updated": result.pages_updated,
                "contradictions_found": len(result.contradictions_found),
                "dry_run": result.dry_run,
                "elapsed_seconds": round(result.elapsed_seconds, 2),
            }, indent=2)

        if tool_name == "query_wiki":
            result = self._wiki.query(
                args["question"],
                scope=args.get("scope"),
                top_k=args.get("top_k"),
            )
            return json.dumps({
                "answer": result.answer,
                "confidence": result.confidence,
                "pages_consulted": result.pages_consulted,
                "answer_page_slug": result.answer_page_slug,
                "elapsed_seconds": round(result.elapsed_seconds, 2),
            }, indent=2)

        if tool_name == "get_context":
            fmt = args.get("format", "xml")
            context = self._wiki.context_for(
                args["query"],
                max_tokens=args.get("max_tokens"),
                fmt=fmt,  # type: ignore[arg-type]
                include_pages=args.get("include_pages"),
            )
            return context

        if tool_name == "lint_wiki":
            result = self._wiki.lint(
                pages=args.get("pages"),
                fix=args.get("fix"),
            )
            return json.dumps({
                "issue_count": len(result.issues),
                "issues": [
                    {
                        "slug": i.slug,
                        "severity": i.severity,
                        "code": i.code,
                        "description": i.description,
                        "auto_fixable": i.auto_fixable,
                    }
                    for i in result.issues
                ],
                "pages_fixed": result.pages_fixed,
                "elapsed_seconds": round(result.elapsed_seconds, 2),
            }, indent=2)

        if tool_name == "list_pages":
            pages = self._wiki.list_pages()
            return json.dumps(
                [
                    {
                        "slug": p.slug,
                        "title": p.title,
                        "type": p.type,
                        "tags": p.tags,
                        "last_updated": p.last_updated.isoformat(),
                        "source_ids": p.source_ids,
                    }
                    for p in pages
                ],
                indent=2,
            )

        if tool_name == "get_page":
            return self._wiki.get_page(args["slug"])

        if tool_name == "wiki_stats":
            return json.dumps(self._wiki.stats(), indent=2)

        raise ValueError(f"Unknown tool: {tool_name!r}")

    def _write_result(self, msg_id: Any, result: Any) -> None:
        response = {"jsonrpc": "2.0", "id": msg_id, "result": result}
        print(json.dumps(response), flush=True)

    def _write_error(self, msg_id: Any, code: int, message: str) -> None:
        response = {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": code, "message": message},
        }
        print(json.dumps(response), flush=True)
