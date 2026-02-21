from app.schemas.event import EventBatch
from app.tasks.events import flush_events_to_clickhouse


class EventService:

    async def process_batch(self, batch: EventBatch) -> dict:
        batch_data = batch.model_dump(mode="json")

        task = flush_events_to_clickhouse.delay(batch_data)

        return {"status": "accepted", "task_id": task.id}
