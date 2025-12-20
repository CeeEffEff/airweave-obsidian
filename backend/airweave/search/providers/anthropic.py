"""Anthropic provider implementation.

Supports text generation, structured output, and reranking via structured output.
Does not support embeddings.
"""

from typing import Any, Dict, List, Optional

try:
    from anthropic import AsyncAnthropic
except ImportError:
    AsyncAnthropic = None

import asyncio
import json

from pydantic import BaseModel
from tiktoken import Encoding

from airweave.api.context import ApiContext

from ._base import BaseProvider, ProviderError
from .schemas import ProviderModelSpec


class AnthropicProvider(BaseProvider):
    """Anthropic LLM provider."""

    MAX_COMPLETION_TOKENS = 4096
    MAX_STRUCTURED_OUTPUT_TOKENS = 4096
    RERANK_SAFETY_TOKENS = 1500

    def __init__(self, api_key: str, model_spec: ProviderModelSpec, ctx: ApiContext) -> None:
        """Initialize Anthropic provider with model specs from defaults.yml."""
        super().__init__(api_key, model_spec, ctx)

        self.use_cli = api_key == "cli"
        self.client = None

        if not self.use_cli:
            if AsyncAnthropic is None:
                raise ImportError("Anthropic package not installed. Install with: pip install anthropic")

            try:
                self.client = AsyncAnthropic(api_key=api_key)
            except Exception as e:
                raise RuntimeError(f"Failed to initialize Anthropic client: {e}") from e

        self.ctx.logger.debug(f"[AnthropicProvider] Initialized (use_cli={self.use_cli}) with model spec: {model_spec}")

        self.llm_tokenizer: Optional[Encoding] = None
        self.rerank_tokenizer: Optional[Encoding] = None

        # Note: Anthropic uses a different tokenizer, but we use tiktoken cl100k_base
        # as a reasonable approximation for budget calculations if configured.
        if model_spec.llm_model:
            self.llm_tokenizer = self._load_tokenizer(model_spec.llm_model.tokenizer, "llm")

        if model_spec.rerank_model and model_spec.rerank_model.tokenizer:
            self.rerank_tokenizer = self._load_tokenizer(model_spec.rerank_model.tokenizer, "rerank")

    async def generate(self, messages: List[Dict[str, str]]) -> str:
        """Generate text completion using Anthropic (SDK or CLI)."""
        if not self.model_spec.llm_model:
            raise RuntimeError("LLM model not configured for Anthropic provider")

        if not messages:
            raise ValueError("Cannot generate completion with empty messages")

        if self.use_cli:
            return await self._generate_cli(messages)

        # Convert OpenAI-style messages to Anthropic-style
        system_prompt = ""
        anthropic_messages = []
        for msg in messages:
            if msg["role"] == "system":
                system_prompt = msg["content"]
            else:
                anthropic_messages.append({"role": msg["role"], "content": msg["content"]})

        try:
            response = await self.client.messages.create(
                model=self.model_spec.llm_model.name,
                messages=anthropic_messages,
                system=system_prompt,
                max_tokens=self.MAX_COMPLETION_TOKENS,
            )
        except Exception as e:
            raise RuntimeError(f"Anthropic completion API call failed: {e}") from e

        content = response.content[0].text
        if not content:
            raise ProviderError("Anthropic returned empty completion content")

        return content

    async def _generate_cli(self, messages: List[Dict[str, str]]) -> str:
        """Generate text completion using Claude Code CLI."""
        prompt = self._format_messages_for_cli(messages)
        return await self._run_claude_cli(prompt)

    async def structured_output(self, messages: List[Dict[str, str]], schema: type[BaseModel]) -> BaseModel:
        """Generate structured output using Anthropic Tool Use (SDK) or CLI."""
        if not self.model_spec.llm_model:
            raise RuntimeError("LLM model not configured for Anthropic provider")

        if not messages:
            raise ValueError("Cannot generate structured output with empty messages")

        if not schema:
            raise ValueError("Schema is required for structured output")

        if self.use_cli:
            return await self._structured_output_cli(messages, schema)

        # Convert OpenAI-style messages to Anthropic-style
        system_prompt = ""
        anthropic_messages = []
        for msg in messages:
            if msg["role"] == "system":
                system_prompt = msg["content"]
            else:
                anthropic_messages.append({"role": msg["role"], "content": msg["content"]})

        # Define tool based on schema
        tool_name = schema.__name__.lower()
        tool = {
            "name": tool_name,
            "description": f"Correctly format the output as {tool_name}",
            "input_schema": schema.model_json_schema(),
        }

        try:
            response = await self.client.messages.create(
                model=self.model_spec.llm_model.name,
                messages=anthropic_messages,
                system=system_prompt,
                tools=[tool],
                tool_choice={"type": "tool", "name": tool_name},
                max_tokens=self.MAX_STRUCTURED_OUTPUT_TOKENS,
            )
        except Exception as e:
            raise RuntimeError(f"Anthropic structured output API call failed: {e}") from e

        # Extract tool use from response
        tool_use = next((block for block in response.content if block.type == "tool_use"), None)
        if not tool_use:
            raise ProviderError("Anthropic did not return a tool call for structured output")

        try:
            parsed = schema.model_validate(tool_use.input)
        except Exception as e:
            raise ProviderError(f"Failed to parse Anthropic structured output: {e}") from e

        return parsed

    async def _structured_output_cli(self, messages: List[Dict[str, str]], schema: type[BaseModel]) -> BaseModel:
        """Generate structured output using Claude Code CLI."""
        prompt = self._format_messages_for_cli(messages)
        return await self._run_claude_cli(prompt, schema=schema)

    async def _run_claude_cli(self, prompt: str, schema: Optional[type[BaseModel]] = None) -> Any:
        """Run the claude CLI command and return the output."""
        # Use simpler model name if it's the new 4.5 version which might not be supported by CLI yet
        model_name = self.model_spec.llm_model.name
        if "4-5" in model_name:
            model_name = "sonnet"  # Fallback to general 'sonnet' alias

        cmd = [
            "claude",
            "-p",
            prompt,
            "--tools",
            "",
            "--no-session-persistence",
            "--dangerously-skip-permissions",
            "--model",
            model_name,
        ]

        if schema:
            cmd.extend(["--output-format", "json"])
            cmd.extend(["--json-schema", json.dumps(schema.model_json_schema())])

        self.ctx.logger.debug(f"[AnthropicProvider] Running CLI command: {' '.join(cmd)}")

        try:
            proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)

            stdout, stderr = await proc.communicate()

            if proc.returncode != 0:
                error_msg = stderr.decode().strip()
                raise ProviderError(f"Claude Code CLI failed with exit code {proc.returncode}: {error_msg}")

            output = stdout.decode().strip()

            if schema:
                data = json.loads(output)
                # Claude Code JSON output wraps the result in structured_output
                structured = data.get("structured_output")
                if structured is None:
                    # Some versions might return it directly or under a different key
                    # based on the schema name, but experiment showed 'structured_output'
                    raise ProviderError("Claude Code did not return 'structured_output' in JSON response")
                return schema.model_validate(structured)

            return output
        except Exception as e:
            if isinstance(e, ProviderError):
                raise
            raise ProviderError(f"Failed to execute Claude Code CLI: {e}")

    def _format_messages_for_cli(self, messages: List[Dict[str, str]]) -> str:
        """Flatten messages into a single prompt string."""
        formatted = []
        for msg in messages:
            role = msg["role"].upper()
            content = msg["content"]
            formatted.append(f"{role}: {content}")
        return "\n\n".join(formatted)

    async def embed(self, texts: List[str]) -> List[List[float]]:
        """Not supported by Anthropic."""
        raise NotImplementedError("Anthropic does not support embeddings")

    async def rerank(self, query: str, documents: List[str], top_n: int) -> List[Dict[str, Any]]:
        """Rerank documents using Anthropic structured output."""
        from airweave.search.prompts import RERANKING_SYSTEM_PROMPT

        if not self.model_spec.rerank_model:
            raise RuntimeError("Rerank model not configured for Anthropic provider")

        if not documents:
            raise ValueError("Cannot rerank empty document list")

        if top_n < 1:
            raise ValueError(f"top_n must be >= 1, got {top_n}")

        # Define schema for reranking
        class RankedResult(BaseModel):
            index: int
            relevance_score: float

        class RerankResult(BaseModel):
            rankings: List[RankedResult]

        # Budget documents to fit in context window
        chosen, user_prompt = self._budget_documents_for_reranking(query, documents)

        # Call LLM with structured output
        rerank_result = await self.structured_output(
            messages=[
                {"role": "system", "content": RERANKING_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            schema=RerankResult,
        )

        if not rerank_result.rankings:
            raise ProviderError("Anthropic returned empty rankings")

        # Map rankings relative to chosen subset back to original indices
        mapped: List[Dict[str, Any]] = []
        for r in rerank_result.rankings:
            if r.index < 0 or r.index >= len(chosen):
                continue
            mapped.append({"index": chosen[r.index], "relevance_score": r.relevance_score})

        return mapped[:top_n]

    def _budget_documents_for_reranking(self, query: str, documents: List[str]) -> tuple[List[int], str]:
        """Select maximum documents that fit in context window and build prompt."""
        from airweave.search.prompts import RERANKING_SYSTEM_PROMPT

        if not self.rerank_tokenizer:
            raise RuntimeError(
                "Rerank tokenizer not initialized. Ensure tokenizer is configured in defaults.yml for Anthropic rerank model."
            )

        if not self.model_spec.rerank_model or not self.model_spec.rerank_model.context_window:
            raise RuntimeError("Context window required for Anthropic reranking")

        context_window = self.model_spec.rerank_model.context_window

        system_prompt = RERANKING_SYSTEM_PROMPT
        header = f"Query: {query}\n\nSearch Results:\n"
        footer = "\n\nPlease rerank these results from most to least relevant to the query."

        # Calculate static token costs
        static_tokens = sum(
            [
                self.count_tokens(system_prompt, self.rerank_tokenizer),
                self.count_tokens(header, self.rerank_tokenizer),
                self.count_tokens(footer, self.rerank_tokenizer),
            ]
        )

        budget = context_window - static_tokens - self.MAX_STRUCTURED_OUTPUT_TOKENS - self.RERANK_SAFETY_TOKENS

        if budget <= 0:
            raise RuntimeError("Insufficient token budget for reranking prompts")

        # Fit as many documents as possible within budget
        chosen: List[int] = []
        running = 0
        for i, doc in enumerate(documents):
            piece = f"[{i}] {doc}"
            piece_tokens = self.count_tokens(piece, self.rerank_tokenizer)
            separator_tokens = 2 if i > 0 else 0  # "\n\n" between documents

            if running + piece_tokens + separator_tokens <= budget:
                chosen.append(i)
                running += piece_tokens + separator_tokens
            else:
                break

        # If no documents fit, we can't proceed
        if not chosen:
            first_doc_tokens = self.count_tokens(f"[0] {documents[0]}", self.rerank_tokenizer) if documents else "N/A"
            raise RuntimeError(
                f"No documents fit within token budget of {budget}. "
                f"Context window: {context_window}, static tokens: {static_tokens}, "
                f"first document tokens: {first_doc_tokens}. "
                "Documents may be too large or context window too small."
            )

        formatted_docs = "\n\n".join([f"[{i}] {documents[i]}" for i in chosen])
        user_prompt = f"{header}{formatted_docs}{footer}"

        return chosen, user_prompt
