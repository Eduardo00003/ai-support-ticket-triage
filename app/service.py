import time

from app.models import TicketInput, TriageResult


class TriageService:
    def __init__(self, store, provider, settings):
        self.store, self.provider, self.settings = store, provider, settings

    def process(self, ticket_id):
        row = self.store.get(ticket_id)
        if row is None:
            raise KeyError(ticket_id)
        token = self.store.claim(ticket_id, self.settings.provider)
        if not token:
            return self.store.get(ticket_id)
        ticket = TicketInput(subject=row["subject"], description=row["description"])
        for attempt in range(self.settings.max_attempts):
            self.store.attempt(ticket_id, token)
            try:
                result = TriageResult.model_validate(self.provider.classify(ticket))
            except Exception as exc:  # noqa: BLE001 -- isolate provider failures and preserve records
                # Persist only the exception type: SDK messages may include private ticket content.
                error = type(exc).__name__
                if attempt + 1 < self.settings.max_attempts:
                    time.sleep(self.settings.retry_delay * (2 ** attempt))
            else:
                self.store.finish(ticket_id, token, result=result.model_dump())
                break
        else:
            self.store.finish(ticket_id, token, error=error)
        return self.store.get(ticket_id)
