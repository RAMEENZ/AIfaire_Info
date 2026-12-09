import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Optional

logger = logging.getLogger(__name__)


class SourceUnavailable(Exception):
    """La source n'a pas répondu (réseau, 4xx/5xx, limite de débit).

    À lever plutôt que de renvoyer ``[]`` : pour un connecteur
    ``replace_on_ingest``, une liste vide sans erreur signifie « retour au
    calme » et efface les événements en cours. Une API en 429 n'a rien dit du
    calme — seule une réponse valide et vide le dit. ``run()`` convertit
    l'exception en ``last_error``, ce qui fait conserver les événements
    existants par l'ingesteur et compter l'échec dans le statut du connecteur.
    """


class BaseConnector(ABC):
    def __init__(self) -> None:
        self.last_run: Optional[datetime] = None
        self.last_error: Optional[str] = None
        self._logger = logging.getLogger(f"connector.{self.name}")

    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @property
    def replace_on_ingest(self) -> bool:
        """If True, old events from this source are deleted before inserting new ones."""
        return False

    @abstractmethod
    async def fetch(self) -> list[dict[str, Any]]:
        pass

    async def run(self) -> list[dict[str, Any]]:
        try:
            self._logger.info("Starting fetch")
            results = await self.fetch()
            self.last_run = datetime.now(timezone.utc)
            self.last_error = None
            self._logger.info("Fetched %d items", len(results))
            return results
        except Exception as exc:
            self.last_run = datetime.now(timezone.utc)
            self.last_error = str(exc)
            self._logger.error("Fetch failed: %s", exc, exc_info=True)
            return []
