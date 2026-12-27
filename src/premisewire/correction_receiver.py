"""A bounded local writer for correction submissions from authenticated callers."""

import inspect
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import KW_ONLY, dataclass
from threading import TIMEOUT_MAX, Condition, Event, Thread, current_thread
from time import perf_counter_ns

from .correction_queue import CorrectionQueue
from .correction_target import _Latest
from .journal import Journal
from .model import WireError
from .protocol import NAME


@dataclass(frozen=True, slots=True, repr=False)
class CorrectionAction:
    """Trusted action and current host inputs, resolved independently of the delivery."""

    journal: Journal
    request: str
    selection: str | None
    _: KW_ONLY
    conversation: str
    stage: str
    writer: str
    latest: _Latest


def _check_timeout(timeout):
    if timeout is not None and (
        type(timeout) not in (int, float) or not 0 <= timeout <= TIMEOUT_MAX
    ):
        raise WireError("expected a finite, nonnegative timeout in seconds")


class CorrectionTicket:
    """A local wait handle. Losing the handle or timing out never cancels the action."""

    __slots__ = ("_ready", "_receipt", "_finished", "_admitted")

    def __init__(self):
        self._ready = Event()
        self._receipt = None
        self._finished = None
        self._admitted = perf_counter_ns()

    @property
    def admitted_ns(self) -> int:
        """Local perf_counter_ns when this submission obtained a slot."""
        return self._admitted

    def _finish(self, receipt):
        self._receipt = receipt
        self._finished = perf_counter_ns()
        self._ready.set()

    def done(self) -> bool:
        """True for both successful and refused completions."""
        return self._ready.is_set()

    @property
    def finished_ns(self) -> int | None:
        """Local perf_counter_ns at completion, or None while pending."""
        return self._finished if self.done() else None

    def result(self, timeout: float | None = None) -> dict:
        """Wait for a verified receipt. A refusal does not establish whether a commit exists."""
        _check_timeout(timeout)
        if not self._ready.wait(timeout):
            raise TimeoutError("correction still pending")
        if self._receipt is None:
            raise WireError("could not confirm correction submission")
        return self._receipt.copy()


@dataclass(frozen=True, slots=True, repr=False)
class _Delivery:
    action: str
    packet: bytes
    ticket: CorrectionTicket


class CorrectionReceiver:
    """One local writer with FIFO ordering per caller and round-robin service across callers.

    Use as a context manager. Admission is volatile. The host owns authentication,
    action identity and retries. Only the underlying queue records durable decisions.
    """

    def __init__(
        self,
        queue: CorrectionQueue,
        resolve: Callable[[str, str], CorrectionAction | None],
        *,
        capacity: int = 32,
        per_caller: int | None = None,
    ):
        if type(queue) is not CorrectionQueue:
            raise WireError("expected a correction queue")
        if not callable(resolve) or any(
            check(fn)
            for fn in (resolve, resolve.__call__)
            for check in (
                inspect.iscoroutinefunction,
                inspect.isgeneratorfunction,
                inspect.isasyncgenfunction,
            )
        ):
            raise WireError("expected a synchronous action resolver")
        if type(capacity) is not int or not 1 <= capacity <= 65536:
            raise WireError("expected capacity between 1 and 65536")
        if per_caller is None:
            per_caller = min(8, capacity)
        if type(per_caller) is not int or not 1 <= per_caller <= capacity:
            raise WireError("expected a per-caller limit within capacity")

        self._queue = queue
        self._resolve = resolve
        self._capacity = capacity
        self._limit = per_caller
        self._pending = 0
        self._closed = False
        self._condition = Condition()
        self._lanes: OrderedDict[str, deque[_Delivery]] = OrderedDict()
        self._thread = Thread(target=self._run, name="correction-receiver", daemon=True)
        self._thread.start()

    @property
    def pending(self) -> int:
        """Number of unfinished submissions, including the current one."""
        with self._condition:
            return self._pending

    def offer(self, packet: bytes, *, caller: str, action: str) -> CorrectionTicket | None:
        """Admit without waiting for space. None means busy and nothing was enqueued."""
        if type(packet) is not bytes or not 1 <= len(packet) <= 1024:
            raise WireError("expected at most 1024 bytes of correction submission")
        if any(type(key) is not str or not NAME.fullmatch(key) for key in (caller, action)):
            raise WireError("expected caller and action identifiers")
        with self._condition:
            if self._closed:
                raise WireError("correction receiver closed")
            if self._pending >= self._capacity:
                return None
            lane = self._lanes.setdefault(caller, deque())
            if len(lane) >= self._limit:
                return None
            ticket = CorrectionTicket()
            lane.append(_Delivery(action, packet, ticket))
            self._pending += 1
            self._condition.notify()
            return ticket

    def _deliver(self, caller, delivery):
        action = self._resolve(caller, delivery.action)
        if type(action) is not CorrectionAction:
            if inspect.iscoroutine(action):
                action.close()
            return None
        return self._queue.submit(
            delivery.packet,
            action.journal,
            action.request,
            action.selection,
            conversation=action.conversation,
            stage=action.stage,
            writer=action.writer,
            latest=action.latest,
        )

    def _run(self):
        try:
            while True:
                with self._condition:
                    self._condition.wait_for(lambda: self._pending or self._closed)
                    if not self._pending:
                        return
                    caller, lane = next(iter(self._lanes.items()))
                    delivery = lane[0]
                # Never hold the admission lock during application or database work.
                try:
                    receipt = self._deliver(caller, delivery)
                except Exception:
                    # Never expose host errors or retain their tracebacks on a ticket.
                    receipt = None
                with self._condition:
                    lane.popleft()
                    if lane:
                        self._lanes.move_to_end(caller)
                    else:
                        del self._lanes[caller]
                    self._pending -= 1
                    delivery.ticket._finish(receipt)
                    del delivery, receipt
        finally:
            # An unexpected worker exit must not strand waiters or admit more work.
            with self._condition:
                self._closed = True
                for lane in self._lanes.values():
                    for delivery in lane:
                        delivery.ticket._finish(None)
                self._lanes.clear()
                self._pending = 0

    def close(self, timeout: float | None = None) -> None:
        """Stop accepting and drain admitted work. A timeout leaves the writer draining."""
        _check_timeout(timeout)
        if current_thread() is self._thread:
            raise WireError("cannot join the correction receiver from its own worker")
        with self._condition:
            self._closed = True
            self._condition.notify()
        self._thread.join(timeout)
        if self._thread.is_alive():
            raise TimeoutError("correction receiver still draining")

    def __enter__(self):
        with self._condition:
            if self._closed:
                raise WireError("correction receiver closed")
        return self

    def __exit__(self, *exc):
        self.close()
