import sys

from redis import Redis
from rq import Queue, Worker

from app.config import get_settings
from app.execution_queue import QUEUE_NAME


def main() -> None:
    settings = get_settings()
    if not settings.redis_url:
        raise SystemExit("Set REDIS_URL before starting the execution worker.")
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise SystemExit("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY before starting the worker.")
    connection = Redis.from_url(settings.redis_url)
    worker = Worker([Queue(QUEUE_NAME, connection=connection)], connection=connection)
    worker.work()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)