"""The job worker: ``python -m app.jobs.worker`` runs the jobs the handlers know.

A worker claims one job at a time, runs its handler as a task and renews the lease at a third
of its length. A requested cancel or a lost lease cancels the handler; a lost lease writes
nothing, since the job is another worker's by then. How a job's end is written - its result, a
``PermanentError``, a retry - is app/jobs/outcome.py. Every third of a lease, busy or idle, the
worker hands expired leases back to the queue. A worker given a ``beat`` (the batches',
app/batches/beat.py) runs it beside, in a task of its own: slow, it delays neither the leases nor the
jobs. A database away for a moment costs a warning, not the worker: the claim waits for the next poll,
an outcome is written again.

On SIGTERM the worker takes no new job and gives the running one JOB_SHUTDOWN_GRACE_S to
finish; then it cancels the handler and hands the job back unspent, for the next worker.

A handler must not block the event loop - the lease is renewed on it, and a blocked loop
loses it. CPU-heavy or blocking work goes through ``asyncio.to_thread`` or a process pool.
"""

import asyncio
import contextlib
import logging
import os
import signal
import socket
import sys
import time
from collections.abc import Callable, Coroutine, Mapping
from typing import Any

import psycopg
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from app.core.error_text import one_line
from app.core.logging import current_request_id, set_request_id
from app.core.metrics import JobOutcome, observe_expired_leases, observe_job, observe_reservations
from app.core.tracing import continue_trace, end_trace
from app.jobs.outcome import Ending, Outcome, PermanentError, Result, say_failure, write_outcome
from app.jobs.queue import Job, LeaseLost, claim, heartbeat, requeue_expired
from app.usage.ledger import book_left_behind

__all__ = ["Handler", "PermanentError", "Result", "Worker", "main"]

log = logging.getLogger("app.jobs.worker")  # also when run as __main__

Handler = Callable[[Job], Coroutine[Any, Any, Result]]
Beat = Callable[[], Coroutine[Any, Any, object]]
# How long a cancelled handler may take to unwind before its job goes back anyway: the deployment
# kills the pod at the end of its grace, and a kill would count the attempt after all
RELEASE_WAIT_S = 2.0
# How long a cancelled handler may take to stop - a third of the lease where that is shorter -
# before its job ends cancelled anyway, or one whose lease is lost is left: a call that ignores
# its cancel, or one slow to unwind (a shielded booking, a rollback), would hold this worker's place
CANCEL_WAIT_S = 5.0


class Worker:
    def __init__(
        self,
        pool: AsyncConnectionPool,
        handlers: Mapping[str, Handler],
        *,
        owner: str,
        lease_s: float = 60.0,
        poll_s: float = 1.0,
        grace_s: float = 20.0,
        beat: Beat | None = None,
        beat_s: float = 5.0,
    ) -> None:
        self.pool = pool
        self.handlers = handlers
        self.owner = owner
        self.lease_s = lease_s
        self.poll_s = poll_s
        self.grace_s = grace_s
        self.beat = beat
        self.beat_s = beat_s
        self._stop = asyncio.Event()  # run's; run_once alone never stops
        # set when the sweep of expired leases, or the beat, broke: the process ends with an error then
        self.broken = False

    async def run(self, stop: asyncio.Event) -> None:
        """Work until ``stop`` is set; the job running then gets ``grace_s`` to finish."""
        self._stop = stop
        beside = [asyncio.create_task(self._sweep_until(stop), name="the sweep of expired leases")]
        if self.beat is not None:
            beside.append(asyncio.create_task(self._beat_until(self.beat, stop), name="the beat"))
        for task in beside:
            task.add_done_callback(self._stop_when_broken)
        try:
            while not stop.is_set():
                try:
                    if await self.run_once():
                        continue
                except (psycopg.Error, PoolTimeout) as error:
                    log.warning("could not claim a job: %s", one_line(error))
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), self.poll_s)
        finally:
            for task in beside:
                task.cancel()
            await asyncio.gather(*beside, return_exceptions=True)

    async def run_once(self) -> bool:
        """Claim and run one job; ``False`` if none waited."""
        if not self.handlers:  # nothing to take: an empty list of kinds still read the queue
            return False
        async with self.pool.connection() as connection:
            job = await claim(connection, self.owner, list(self.handlers), self.lease_s)
        if job is None:
            return False
        if self._stop.is_set():  # told to stop while the claim was on its way: not started, back
            await self._write(job, None, "released")
            return True
        await self._run(job)
        return True

    async def _run(self, job: Job) -> None:
        # the job's lines, the handler's and this worker's, carry the trace of its request - in
        # the request id too, the one a text line shows
        trace = continue_trace(job.trace_id)
        request_id = current_request_id()
        if job.trace_id:
            set_request_id(job.trace_id)
        try:
            await self._run_traced(job)
        finally:
            set_request_id(request_id)
            end_trace(trace)

    async def _run_traced(self, job: Job) -> None:
        started = time.perf_counter()
        task: asyncio.Task[Result] = asyncio.create_task(self.handlers[job.kind](job))
        try:
            ending = await self._keep_alive(job, task)
        finally:
            if not task.done():  # this worker itself is being cancelled
                task.cancel()
        if ending == "released":
            # handed back whatever the handler does with its cancel; its outcome is not wanted,
            # but a failure on the way out is said, by its type - asyncio would log its words
            _unwind(job, task)
            await asyncio.wait({task}, timeout=RELEASE_WAIT_S)
            elapsed = time.perf_counter() - started
            written = await self._write(job, None, ending)
            observe_job(job.kind, ending if written else "lost", elapsed)
            return
        # a third of the lease at most: the beat that told of the cancel has just renewed it, so a
        # job that ends cancelled is ended by this worker, not by a sweep; a lost lease is not
        # written, the bound only frees this worker
        wait_s = min(CANCEL_WAIT_S, self.lease_s / 3)
        if ending in ("cancelled", "lost") and not (await asyncio.wait({task}, timeout=wait_s))[0]:
            # the handler does not stop: a cancelled job ends cancelled all the same, this worker
            # takes the next, and what the handler still writes finds its lease gone
            log.warning(
                "job %s (%s) did not stop within %.1f s of its %s; it is left to unwind",
                job.id,
                job.kind,
                wait_s,
                "cancel" if ending == "cancelled" else "lost lease",
            )
            _unwind(job, task)
            written = ending == "cancelled" and await self._write(job, None, ending)
            observe_job(job.kind, ending if written else "lost", time.perf_counter() - started)
            return
        outcomes: tuple[Outcome] = await asyncio.gather(task, return_exceptions=True)
        [outcome] = outcomes
        elapsed = time.perf_counter() - started
        if ending is None and isinstance(outcome, LeaseLost):
            ending = "lost"  # the handler saw it first, writing its progress
        say_failure(job, outcome, ending)
        if ending == "lost":
            log.warning("lost the lease of job %s (%s); another worker has it", job.id, job.kind)
            observe_job(job.kind, ending, elapsed)
            return
        # counted as written: an outcome the lease no longer covers is dropped, the run lost
        written = await self._write(job, outcome, ending)
        observe_job(job.kind, (ending or _how_it_ended(outcome)) if written else "lost", elapsed)

    async def _keep_alive(self, job: Job, task: asyncio.Task[Any]) -> Ending:
        """Renew the lease while the handler runs; how it was stopped, if it was.

        Once the worker is told to stop, the handler gets ``grace_s`` before it is cancelled.
        """
        loop = asyncio.get_running_loop()
        beat_s = self.lease_s / 3
        next_beat = loop.time() + beat_s
        deadline: float | None = None
        stopping = asyncio.ensure_future(self._stop.wait())
        try:
            while not task.done():
                wake = next_beat if deadline is None else min(next_beat, deadline)
                waiting = {task} if stopping.done() else {task, stopping}
                await asyncio.wait(
                    waiting, timeout=max(0.0, wake - loop.time()), return_when=asyncio.FIRST_COMPLETED
                )
                if task.done():
                    return None
                if stopping.done() and deadline is None:
                    deadline = loop.time() + self.grace_s
                    log.info("stopping: job %s (%s) gets %.0f s to finish", job.id, job.kind, self.grace_s)
                if deadline is not None and loop.time() >= deadline:
                    task.cancel()
                    return "released"
                if loop.time() >= next_beat:
                    next_beat = loop.time() + beat_s
                    ending = await self._beat(job, task)
                    if ending is not None:
                        return ending
            return None
        finally:
            stopping.cancel()

    async def _beat(self, job: Job, task: asyncio.Task[Any]) -> Ending:
        try:
            async with self.pool.connection() as connection:
                cancel_requested = await heartbeat(connection, job, self.lease_s)
        except LeaseLost:
            task.cancel()
            return "lost"
        except (psycopg.Error, PoolTimeout) as error:
            # the database is away for a moment: the next beat may still be in time
            log.warning("could not renew the lease of job %s: %s", job.id, one_line(error))
            return None
        if cancel_requested:
            task.cancel()
            return "cancelled"
        return None

    async def _write(self, job: Job, outcome: Outcome, ending: Ending) -> bool:
        return await write_outcome(self.pool, job, outcome, ending, lease_s=self.lease_s)

    def _stop_when_broken(self, beside: asyncio.Task[None]) -> None:
        """A sweep, or a beat, that died of something unforeseen stops the worker: without it every dead
        worker's job, or every batch, would stay stranded, and a restarted pod starts it again."""
        if beside.cancelled() or beside.exception() is None:
            return
        log.error("%s broke; the worker stops", beside.get_name(), exc_info=beside.exception())
        self.broken = True
        self._stop.set()

    async def _sweep_until(self, stop: asyncio.Event) -> None:
        """Hand expired leases back every third of a lease, whether this worker is busy or not."""
        while not stop.is_set():
            await self._hand_back_expired()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), self.lease_s / 3)

    async def _beat_until(self, beat: Beat, stop: asyncio.Event) -> None:
        """Run ``beat`` every ``beat_s``, one at a time, whether this worker is busy or not."""
        while not stop.is_set():
            try:
                await beat()
            except (psycopg.Error, PoolTimeout) as error:
                log.warning("the beat did not get through: %s", one_line(error))
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), self.beat_s)

    async def _hand_back_expired(self) -> None:
        try:
            async with self.pool.connection() as connection:
                handed_back = await requeue_expired(connection)
                # what attempts of dead workers held: their jobs run no attempt now
                abandoned = await book_left_behind(connection)
        except (psycopg.Error, PoolTimeout) as error:
            log.warning("could not look for expired leases: %s", one_line(error))
            return
        observe_expired_leases(handed_back)
        observe_reservations("abandoned", abandoned)
        if handed_back:
            log.info("handed %d job(s) with an expired lease back", len(handed_back))


def _how_it_ended(outcome: Outcome) -> JobOutcome:
    """The outcome label of a run its handler ended (app/core/metrics.py)."""
    if isinstance(outcome, PermanentError):
        return "failed"
    if isinstance(outcome, BaseException):
        return "error"
    return "done"


# handlers left to unwind after their job ended, held until they do: the loop keeps weak ones
_UNWINDING: set[asyncio.Task[Any]] = set()


def _unwind(job: Job, handler: asyncio.Task[Any]) -> None:
    _UNWINDING.add(handler)
    handler.add_done_callback(_UNWINDING.discard)
    handler.add_done_callback(lambda finished: _report_unwinding(job, finished))


# how long a stopping worker waits for reservations handed back (app/llm/booking.py)
HAND_BACKS_WAIT_S = 5.0


def _report_unwinding(job: Job, handler: asyncio.Task[Any]) -> None:
    if handler.cancelled() or handler.exception() is None:
        return
    if isinstance(handler.exception(), LeaseLost):  # what a handler left to unwind is meant to meet
        log.info("the handler of job %s (%s) stopped at its lease", job.id, job.kind)
        return
    log.warning(
        "the handler of job %s (%s) failed while it stopped: %s",
        job.id,
        job.kind,
        type(handler.exception()).__name__,
    )


async def _serve() -> int:
    from app.core.settings import Settings
    from app.core.storage import open_storage
    from app.core.storage_async import AsyncStorage
    from app.db.pool import worker_pool
    from app.jobs.context import JobContext
    from app.jobs.handlers import beat_for, handlers_for
    from app.jobs.probes import probe_server, start_serving
    from app.llm.booking import hand_backs_done
    from app.llm.client import LazyModel
    from app.llm.settings import LLMSettings

    settings = Settings()
    llm = LLMSettings()
    model = LazyModel(llm)
    stop = asyncio.Event()
    _stop_on_signals(stop)
    # Its jobs read and write objects: without its store the worker does not start (the error
    # names the setting), rather than spend an attempt of each job. Opening may ask the service.
    storage = AsyncStorage(await asyncio.to_thread(open_storage, settings))
    pool = worker_pool(settings)
    await pool.open(wait=False)
    try:
        context = JobContext(pool=pool, storage=storage, settings=settings, llm=llm, model=model)
        # in a thread: a worker that embeds reads its model's files whole
        handlers = await asyncio.to_thread(handlers_for, context, settings.worker_kind_list)
        if not handlers:
            log.warning("no job handlers are registered: the worker idles")
        owner = f"{socket.gethostname()}:{os.getpid()}"
        worker = Worker(
            pool,
            handlers,
            owner=owner,
            lease_s=settings.job_lease_s,
            poll_s=settings.job_poll_s,
            grace_s=settings.job_shutdown_grace_s,
            beat=beat_for(context, handlers),
        )
        # /health and /metrics on the internal port, answering before the worker says it takes jobs
        probes = probe_server(settings.host, settings.internal_port, pool=pool)
        serving = await start_serving(probes)
        log.info("worker %s takes %s", owner, sorted(handlers) or "nothing")
        try:
            await worker.run(stop)
        finally:
            probes.should_exit = True
            await serving
    finally:
        try:
            await model.close()
        finally:
            try:  # a reservation a cancel came upon is handed back on the pool: a while for it, then on
                if left := await hand_backs_done(within=HAND_BACKS_WAIT_S):
                    log.warning("%d reservation hand-backs left to the sweeper", left)
            finally:
                await pool.close()  # whatever the model's client did on closing
    # a supervisor restarts a worker that ended with an error
    return 1 if worker.broken else 0


def _stop_on_signals(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for name in ("SIGTERM", "SIGINT"):
        number = getattr(signal, name, None)
        if number is None:
            continue
        try:
            loop.add_signal_handler(number, stop.set)
        except NotImplementedError:  # Windows: no signal handlers on the loop
            signal.signal(number, lambda *_: loop.call_soon_threadsafe(stop.set))


def main() -> int:
    from app.core.logging import configure_logging
    from app.core.settings import Settings
    from app.core.storage import StorageNotConfigured
    from app.jobs.handlers import ModelsMissing, UnknownJobKind
    from app.llm.budget import TokenizerMissing
    from app.llm.settings import LLMSettings
    from app.llm.startup import check_model_layer

    settings = Settings()
    llm = LLMSettings()
    configure_logging(settings.log_level, settings.log_format, stream=sys.stdout)
    try:
        check_model_layer(llm)
    except (ValueError, TokenizerMissing) as error:
        log.error("%s", error)
        return 1
    try:
        # psycopg's async mode needs a selector loop; Windows' default is the proactor
        return asyncio.run(_serve(), loop_factory=asyncio.SelectorEventLoop)
    except (StorageNotConfigured, UnknownJobKind, ModelsMissing) as error:
        log.error("%s", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
