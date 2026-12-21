"""The worker: processes the stored batches, one at a time, in the order of arrival.

It runs in a thread of the receiver process and has its own database connection, so the status
and `/health` answer while it works. It starts with the receiver and processes each batch that
the receiver stored before. A batch that fails is tried again. After `max_tries` failed tries the
batch stops the queue (rule 9 of docs/format.md): the status shows `batches_failed` and
`last_error`, and the worker processes nothing more until the next start.
"""

import json
import logging
import threading
import time
import traceback
from collections import Counter

from .ingest import UUID, make_plan
from .store import Pending, Store

log = logging.getLogger("bodyhook_coach.worker")


class Worker:
    def __init__(self, store: Store, max_tries: int = 5, retry_delay_s: float = 5.0):
        self._store = store
        self._max_tries = max_tries
        self._retry_delay_s = retry_delay_s
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._store.reset_failed()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="bodyhook-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join()
            self._thread = None

    def close(self) -> None:
        self._store.close()

    def notify(self) -> None:
        """A batch arrived."""
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            try:
                pending = self._store.next_pending()
            except Exception as error:  # noqa: BLE001 - the thread must not end
                self._log_error("cannot read the queue", error)
                self._stop.wait(self._retry_delay_s)
                continue
            if pending is None or pending.failed:
                self._wake.wait()  # an arriving batch or a stop wakes it
                continue
            self._process(pending)

    def _process(self, pending: Pending) -> None:
        try:
            started = time.perf_counter()
            batch = json.loads(pending.body)
            plan = make_plan(batch)
            self._store.save(plan, pending.seq)
        except Exception as error:  # noqa: BLE001 - every failure is a failed try
            self._failed(pending, error)
            return
        types = Counter(s.type for s in plan.usable)
        log.info(
            "processed batch=%s samples=%d unusable=%d deleted=%d skipped_deletions=%d types=%s seconds=%.3f",
            pending.batch_id if UUID.fullmatch(pending.batch_id) else "-",
            len(plan.usable),
            len(plan.unusable),
            len(plan.deleted),
            plan.skipped_deletions,
            dict(sorted(types.items())),
            time.perf_counter() - started,
        )

    def _failed(self, pending: Pending, error: Exception) -> None:
        give_up = pending.tries + 1 >= self._max_tries
        self._log_error(
            f"batch {pending.batch_id} failed, try {pending.tries + 1} of {self._max_tries}", error
        )
        try:
            # The code is the name of the error. A message can contain values from the batch.
            self._store.record_failure(pending.seq, type(error).__name__, give_up)
        except Exception as record_error:  # noqa: BLE001
            self._log_error("cannot record the failure", record_error)
        if give_up:
            log.error("the queue is stopped at batch=%s", pending.batch_id)
        else:
            self._stop.wait(self._retry_delay_s)

    @staticmethod
    def _log_error(text: str, error: Exception) -> None:
        # Log the place, not the message: a message can contain values from the batch.
        frame = traceback.extract_tb(error.__traceback__)[-1]
        log.error("%s: %s at %s:%d", text, type(error).__name__, frame.filename, frame.lineno)
