"""Common provider interface for ASTRA's hybrid AI adapters."""

from abc import ABC, abstractmethod
from typing import Any, Dict, Iterable, Iterator, List, Optional


class AIProviderError(Exception):
    """Base error raised by AI provider adapters."""


class AIProviderUnavailable(AIProviderError):
    """Provider is disabled, unreachable, or the requested model is absent."""


class AIProviderTimeout(AIProviderError):
    """Provider did not respond within the configured timeout."""


class AIProviderCancelled(AIProviderError):
    """The caller requested cancellation of an in-flight generation."""


class AIProviderBadRequest(AIProviderError):
    """Input or provider response failed validation."""


class AIProvider(ABC):
    """Abstract interface implemented by Ollama, cloud and rule-based providers."""

    name = "base"
    supports_streaming = False

    @abstractmethod
    def generate_response(
        self,
        messages: List[Dict[str, str]],
        stop_event: Any = None,
        **options: Any,
    ) -> str:
        """Return a complete assistant response as plain text."""

    @abstractmethod
    def stream_response(
        self,
        messages: List[Dict[str, str]],
        stop_event: Any = None,
        **options: Any,
    ) -> Iterator[str]:
        """Yield response text chunks, stopping promptly when cancelled."""

    @abstractmethod
    def check_health(self) -> Dict[str, Any]:
        """Return a safe, non-secret health/status dictionary."""

    @abstractmethod
    def extract_structured_data(
        self,
        prompt: str,
        schema: Optional[Dict[str, Any]] = None,
        stop_event: Any = None,
        **options: Any,
    ) -> Any:
        """Extract validated JSON data for an allow-listed ASTRA action."""

    @abstractmethod
    def get_model_info(self) -> Dict[str, Any]:
        """Return safe model metadata without credentials or endpoint secrets."""


def check_cancelled(stop_event: Any) -> None:
    """Raise if a threading.Event-like cancellation token is set."""

    if stop_event is not None and stop_event.is_set():
        raise AIProviderCancelled("Generation was cancelled.")


def iter_with_cancellation(chunks: Iterable[str], stop_event: Any = None) -> Iterator[str]:
    """Yield chunks while checking a cancellation token between chunks."""

    for chunk in chunks:
        check_cancelled(stop_event)
        if chunk:
            yield chunk
