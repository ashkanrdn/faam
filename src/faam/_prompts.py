"""Prompt templates for all LLM calls.

All templates are plain Python strings with ``{placeholder}`` substitution.
No logic lives here — only the text of each prompt.
"""

# ---------------------------------------------------------------------------
# Ingest — Prompt A: Extract & Route
# ---------------------------------------------------------------------------

INGEST_EXTRACT_ROUTE = """\
You are a wiki architect. Your task is to analyse a new source document and decide \
how it should be integrated into an existing wiki.

## Current Wiki Index

The following pages currently exist in the wiki. Each row is:
slug | title | type | tags

{index_table}

## New Source Document

Source ID: {source_id}
Original name: {original_name}
Metadata: {metadata}

--- BEGIN SOURCE ---
{source_text}
--- END SOURCE ---

## Your Task

Analyse the source and produce a JSON response with exactly this structure:

{{
  "source_summary": "<2-3 sentence summary of what this source is about>",
  "new_pages": [
    {{
      "slug": "<subdir/kebab-case-slug>",
      "title": "<Page Title>",
      "type": "<concept|entity|source|meta>",
      "tags": ["tag1", "tag2"],
      "content_outline": "<brief description of what this page should contain>"
    }}
  ],
  "update_pages": [
    {{
      "slug": "<existing-slug>",
      "reason": "<why this page needs updating>"
    }}
  ],
  "contradictions": [
    {{
      "existing_page_slug": "<slug>",
      "existing_claim": "<what the wiki currently says>",
      "new_claim": "<what the new source says>",
      "resolution": "flagged"
    }}
  ]
}}

Rules:
- Slugs must be lowercase, hyphens only, include a subdir prefix: \
``concepts/``, ``entities/``, ``meta/``
- Only add to ``update_pages`` slugs that already exist in the index table above
- A single source typically touches 3-8 pages total (new + updated)
- If nothing in the wiki conflicts, ``contradictions`` should be an empty list
- Respond with valid JSON only, no markdown fences
"""

# ---------------------------------------------------------------------------
# Ingest — Prompt B: Page Synthesis
# ---------------------------------------------------------------------------

INGEST_SYNTHESISE_NEW_PAGE = """\
You are a technical wiki editor. Write a new wiki page based on the information \
extracted from a source document.

## Source Document (excerpt relevant to this page)

{source_text}

## Page to Write

Title: {title}
Slug: {slug}
Type: {page_type}
Tags: {tags}
Content outline: {content_outline}

## Frontmatter Schema

Every page must start with YAML frontmatter in this exact format:

```yaml
---
title: "{title}"
slug: "{slug}"
type: {page_type}
tags: {tags_yaml}
created_at: "{now}"
last_updated: "{now}"
source_ids: ["{source_id}"]
related_pages: []
contradictions: []
faam_version: "0.1"
---
```

## Instructions

Write the complete markdown page including frontmatter. The page body should be:
- Factual and concise — this is reference material, not an essay
- Well-structured with headings
- Written in present tense
- Include cross-references to related topics using ``[[slug]]`` syntax where relevant

Respond with the complete markdown page only. No commentary before or after.
"""

INGEST_SYNTHESISE_UPDATED_PAGE = """\
You are a technical wiki editor. Update an existing wiki page to incorporate \
new information from a source document.

## Existing Page

{existing_content}

## New Source Document (excerpt relevant to this page)

{source_text}

## Reason for Update

{update_reason}

## Instructions

Produce the complete updated page content including frontmatter. When updating:
- Preserve the ``created_at`` value from the original frontmatter
- Update ``last_updated`` to: {now}
- Add ``{source_id}`` to the ``source_ids`` list if not already present
- Merge new information naturally into existing sections
- Do not delete existing content unless the new source clearly supersedes it
- If new information contradicts existing content, note the contradiction inline
  with a ``> **Note:** ...`` blockquote

Respond with the complete updated markdown page only. No commentary.
"""

# ---------------------------------------------------------------------------
# Query — Prompt Q1: Relevance Ranking
# ---------------------------------------------------------------------------

QUERY_RANK_PAGES = """\
You are a knowledge retrieval specialist. Given a user question and a list of \
wiki pages, select the most relevant pages to consult.

## Question

{question}

## Available Wiki Pages

{index_table}

## Task

Return a JSON list of the most relevant page slugs, in order of relevance:

{{
  "ranked_pages": [
    {{"slug": "<slug>", "reason": "<one sentence why this page is relevant>"}},
    ...
  ]
}}

- Include at most {top_k} pages
- Only include pages that genuinely help answer the question
- If no pages are relevant, return an empty list
- Respond with valid JSON only
"""

# ---------------------------------------------------------------------------
# Query — Prompt Q2: Answer Synthesis
# ---------------------------------------------------------------------------

QUERY_SYNTHESISE_ANSWER = """\
You are a knowledgeable assistant answering a question from a curated wiki.

## Question

{question}

## Relevant Wiki Pages

{pages_content}

## Task

Answer the question based on the wiki content above. Your response must be a JSON object:

{{
  "answer": "<full answer in markdown>",
  "confidence": "<high|medium|low|none>",
  "supporting_pages": ["slug1", "slug2"]
}}

Confidence levels:
- ``high``: the wiki directly and completely answers the question
- ``medium``: the wiki partially answers, or requires inference
- ``low``: the wiki has tangentially related information
- ``none``: the wiki does not contain relevant information

- Cite sources inline using ``[page title](slug)`` syntax
- If confidence is ``none``, still write a helpful "not found" answer explaining \
what the wiki does and doesn't cover
- Respond with valid JSON only
"""

# ---------------------------------------------------------------------------
# Lint — Prompt L1: LLM-Assisted Checks
# ---------------------------------------------------------------------------

LINT_ANALYSE_PAGES = """\
You are a wiki quality analyst. Review the following wiki pages and identify issues.

## Pages to Review

{pages_content}

## Known Sources

{source_registry}

## Task

Return a JSON list of issues found:

{{
  "issues": [
    {{
      "slug": "<page-slug>",
      "severity": "<error|warning|info>",
      "code": "<broken_link|stale_source_ref|near_duplicate|oversized_page|unresolved_contradiction>",
      "description": "<clear description of the issue>",
      "auto_fixable": false
    }}
  ]
}}

Issue types to look for:
- ``stale_source_ref``: a page references a concept that newer sources have superseded
- ``near_duplicate``: two pages cover nearly the same topic and could be merged
- ``oversized_page``: a page is so long it should be split into sub-pages
- ``unresolved_contradiction``: a contradiction listed in frontmatter that hasn't been addressed

- Only report genuine issues, not stylistic preferences
- If no issues found, return {{"issues": []}}
- Respond with valid JSON only
"""

# ---------------------------------------------------------------------------
# Contradiction Resolution — Prompt C (lint fix)
# ---------------------------------------------------------------------------

LINT_RESOLVE_CONTRADICTION = """\
You are a wiki editor resolving a factual contradiction between two claims.

## Existing Page

{existing_content}

## Contradiction

Existing claim: {existing_claim}
New claim (from source {source_id}): {new_claim}

## Task

Produce the complete updated page that resolves this contradiction.
Choose the most appropriate resolution:
- If the new claim supersedes the old: update the content and set resolution to "superseded"
- If both claims are valid in different contexts: merge them and set resolution to "merged"
- If genuinely unresolvable: flag it clearly and set resolution to "flagged"

Update the frontmatter ``contradictions`` list entry accordingly.
Respond with the complete updated markdown page only.
"""
