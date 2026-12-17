"""Run gate: at most `limit` orders execute at once; the rest wait in line, first come first served.
In-process (one worker). If you start two workers, each has its own gate, so the instance limit doubles: run one worker."""
import asyncio


class RunGate:
    def __init__(self, limit: int):
        if limit < 1:
            raise ValueError("limit must be at least 1")
        self.limit = limit
        self._sem = asyncio.Semaphore(limit)   # asyncio.Semaphore wakes waiters in FIFO order
        self.running = 0
        self.waiting = 0

    async def __aenter__(self):
        self.waiting += 1
        try:
            await self._sem.acquire()
        finally:
            self.waiting -= 1
        self.running += 1
        return self

    async def __aexit__(self, *exc):
        self.running -= 1
        self._sem.release()
