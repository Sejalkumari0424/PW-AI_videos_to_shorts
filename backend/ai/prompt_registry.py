"""Prompt Registry — loads per-category analysis prompts from a JSON file."""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

_DEFAULT_PATH = Path(__file__).parent / "prompts" / "category_prompts.json"

DISPLAY_NAMES: dict[str, str] = {
    "motivation": "Motivation",
    "storytelling": "Storytelling",
    "topic_explanation": "Topic Explanation",
    "tips_and_tricks": "Tips & Tricks",
    "qa": "Q&A",
    "interview": "Interview",
    "podcast": "Podcast",
    "case_study": "Case Study",
    "news": "News / Current Affairs",
    "tutorial": "Tutorial / How-To",
}

AUTO_DETECT_CATEGORY = "topic_explanation"  # fallback when detection fails


class PromptRegistry:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or _DEFAULT_PATH
        self._prompts: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.is_file():
            raise FileNotFoundError(
                f"Prompt registry file not found: {self._path.resolve()}"
            )
        with open(self._path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError(f"Prompt file must be a JSON object: {self._path}")
        for key, value in data.items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    f"Prompt for category '{key}' is blank or not a string"
                )
            self._prompts[key] = value
        logger.info(
            "PromptRegistry loaded %d categories from %s",
            len(self._prompts),
            self._path,
        )

    def list_categories(self) -> list[str]:
        """Sorted list of available category keys."""
        return sorted(self._prompts.keys())

    def get_prompt(self, category: str) -> str:
        """Return the prompt template for a category. Raises KeyError if unknown."""
        if category not in self._prompts:
            valid = self.list_categories()
            raise KeyError(
                f"Unknown category '{category}'. Valid categories: {valid}"
            )
        return self._prompts[category]

    def override_prompt(self, category: str, prompt: str) -> None:
        """Replace in-memory prompt for this session (does not write to disk)."""
        if category not in self._prompts:
            valid = self.list_categories()
            raise KeyError(
                f"Cannot override unknown category '{category}'. Valid: {valid}"
            )
        if not prompt or not prompt.strip():
            raise ValueError("Prompt must not be blank")
        self._prompts[category] = prompt
        logger.info("PromptRegistry: overrode prompt for '%s' (in-memory only)", category)

    def get_display_name(self, category: str) -> str:
        return DISPLAY_NAMES.get(category, category.replace("_", " ").title())

    def list_display_options(self) -> list[dict[str, str]]:
        """Returns [{"key": "motivation", "label": "Motivation"}, ...] sorted by label."""
        return sorted(
            [
                {"key": k, "label": self.get_display_name(k)}
                for k in self._prompts
            ],
            key=lambda x: x["label"],
        )


@lru_cache(maxsize=1)
def get_prompt_registry() -> PromptRegistry:
    return PromptRegistry()
