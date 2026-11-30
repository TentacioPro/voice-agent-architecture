"""Post-call worker process: `python -m voice_runtime.workflow.postcall.worker`. Safe to kill and restart at any point."""

from __future__ import annotations

import logging
import os
import signal
import time

from voice_runtime.studio_platform.studio.db import DB
from voice_runtime.workflow.postcall.engine import claim_completion, claim_outbox, deliver, run_completion, sweep

log = logging.getLogger("postcall")
_stop = False


def _sig(*_):
    global _stop
    _stop = True


def loop_once(db: DB) -> int:
    did = 0
    claim = claim_completion(db)
    if claim:
        call_id, token, steps = claim
        try:
            failed = run_completion(db, call_id, token, steps)
            log.info("completion %s done, failed steps=%s", call_id, failed)
        except RuntimeError as e:
            log.warning("completion %s stopped: %s", call_id, e)
        did += 1
    item = claim_outbox(db)
    if item:
        st = deliver(db, item)
        log.info("outbox %s (%s) -> %s", item["id"], item["kind"], st)
        did += 1
    return did


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    signal.signal(signal.SIGTERM, _sig)
    signal.signal(signal.SIGINT, _sig)
    db = DB()
    last_sweep = 0.0
    log.info("postcall worker started, db=%s", db.path)
    while not _stop:
        if time.time() - last_sweep > 30:
            n = sweep(db)
            if n:
                log.info("sweeper released %d expired completion leases", n)
            last_sweep = time.time()
        if loop_once(db) == 0:
            time.sleep(float(os.environ.get("POSTCALL_IDLE_S", "1.0")))
    log.info("postcall worker stopped")


if __name__ == "__main__":
    main()
