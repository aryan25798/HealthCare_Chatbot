"""Abstract RouterService interface for patient triage routing."""

from abc import ABC, abstractmethod

from app.schemas.triage import ChatRequest, RouterDecision


class RouterService(ABC):
    """Abstract base class for triage routers."""

    @abstractmethod
    def decide(self, request: ChatRequest) -> RouterDecision:
        """Analyze patient request and return a validated RouterDecision."""
