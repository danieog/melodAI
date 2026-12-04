"""Turn ranked songs and retrieved context into a natural-language explanation."""
import logging
import os
from typing import List, Optional, Tuple

from .models import Recommendation, UserProfile

logger = logging.getLogger(__name__)

LLM_MODEL = "openai/gpt-oss-120b"
SONGS_TO_EXPLAIN = 3


def build_prompt(
    profile: UserProfile, recs: List[Recommendation], context_docs: List[str]
) -> str:
    energy, acousticness = profile.energy, profile.acousticness
    preferences = [
        f"- {label}: {value}"
        for label, value in (
            ("Genre", profile.genre),
            ("Mood", profile.mood),
            ("Energy", None if energy is None else f"{energy * 10:.0f}/10"),
            ("Acousticness", None if acousticness is None else f"{acousticness * 10:.0f}/10"),
            ("In their words", profile.vibe),
            ("Previously liked", ", ".join(profile.liked)),
        )
        if value
    ]
    lines = ["User preferences:", *(preferences or ["- none given"])]

    if context_docs:
        lines += ["", "Music Knowledge Base:", *(f"- {doc}" for doc in context_docs)]

    lines += ["", "Recommended songs:"]
    for number, rec in enumerate(recs[:SONGS_TO_EXPLAIN], 1):
        song = rec.song
        lines.append(
            f'{number}. "{song.title}" by {song.artist} (genre: {song.genre}, '
            f"mood: {song.mood}, energy: {song.energy * 10:.1f}/10, "
            f"match confidence: {rec.confidence_label})"
        )

    lines += [
        "",
        "You are a friendly music recommendation assistant. For each song above, "
        "write 1-2 sentences on why it suits this listener. Only mention songs from "
        "the list, and say so plainly when a match confidence is Low. Reply in plain text with no markdown and no emojis.",
    ]
    if context_docs:
        lines.append("Use the Music Knowledge Base to make the explanations specific.")
    return "\n".join(lines)


def template_explanation(recs: List[Recommendation]) -> str:
    """Deterministic explanation built from the score reasons (no LLM)."""
    return "\n".join(
        f"{number}. {rec.song.title} by {rec.song.artist} "
        f"({rec.confidence_label} confidence): {'; '.join(rec.reasons)}."
        for number, rec in enumerate(recs[:SONGS_TO_EXPLAIN], 1)
    )


class Explainer:
    """Calls Groq when a key is configured, otherwise uses the template."""

    def __init__(self, client=None):
        if client is None:
            key = os.environ.get("GROQ_API_KEY", "").strip()
            if key and key != "your_key_here":
                from groq import Groq

                client = Groq(api_key=key)
        self.client = client

    def explain(
        self,
        profile: UserProfile,
        recs: List[Recommendation],
        context_docs: List[str],
    ) -> Tuple[str, str, Optional[str]]:
        """Return (text, source, error); source is "llm", "template" or "none"."""
        if not recs:
            return "", "none", None
        if self.client is None:
            return template_explanation(recs), "template", None
        try:
            response = self.client.chat.completions.create(
                model=LLM_MODEL,
                messages=[
                    {"role": "user", "content": build_prompt(profile, recs, context_docs)}
                ],
            )
            text = (response.choices[0].message.content or "").strip()
            if not text:
                raise ValueError("empty response from the model")
            return text, "llm", None
        except Exception as exc:  # any provider failure must not break results
            logger.error("LLM explanation failed: %s", exc)
            return template_explanation(recs), "template", str(exc)
