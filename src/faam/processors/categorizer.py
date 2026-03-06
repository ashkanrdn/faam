"""LLM-based conversation categorizer using instructor + litellm for local models."""

from __future__ import annotations

import instructor
from litellm import completion

from faam.models import Category, Conversation


CATEGORIZE_PROMPT = """\
You are a conversation classifier. Given a conversation between a user and an AI assistant, \
assign a category, tags, and a one-sentence summary.

Categories should be one of:
- web-development
- backend-development
- data-science
- devops-infrastructure
- mobile-development
- ai-ml
- writing-content
- research
- debugging
- code-review
- architecture-design
- general

Conversation title: {title}
Source: {source}

First few messages:
{messages}
"""


class Categorizer:
    def __init__(self, model: str = "ollama/llama3.2"):
        """Initialize with a litellm-compatible model string.

        Examples:
            - "ollama/llama3.2" (local via Ollama)
            - "ollama/mistral" (local via Ollama)
            - "anthropic/claude-haiku-4-5-20251001" (API)
        """
        self.model = model
        self.client = instructor.from_litellm(completion)

    def categorize(self, conversation: Conversation) -> Category:
        """Categorize a single conversation using the LLM."""
        messages_text = ""
        for msg in conversation.messages[:6]:
            role = msg.role.value.upper()
            content = msg.content[:300]
            messages_text += f"**{role}**: {content}\n\n"

        prompt = CATEGORIZE_PROMPT.format(
            title=conversation.title,
            source=conversation.source.value,
            messages=messages_text,
        )

        return self.client.chat.completions.create(
            model=self.model,
            response_model=Category,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=300,
        )

    def categorize_batch(self, conversations: list[Conversation]) -> list[Category]:
        """Categorize multiple conversations."""
        results = []
        for conv in conversations:
            try:
                cat = self.categorize(conv)
                results.append(cat)
            except Exception as e:
                # Fallback: assign general category on failure
                results.append(Category(
                    category="general",
                    tags=[],
                    summary=f"Categorization failed: {e}",
                ))
        return results
