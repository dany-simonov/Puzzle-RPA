import concurrent.futures
import time

from backend.guardrails.audit import GuardrailError

_pool = concurrent.futures.ThreadPoolExecutor(max_workers=8, thread_name_prefix="watchdog")


def run_with_timeout(fn, timeout: float, what: str = "calc"):
    started = time.perf_counter()
    future = _pool.submit(fn)
    try:
        result = future.result(timeout=timeout)
    except concurrent.futures.TimeoutError:
        future.cancel()
        raise GuardrailError(
            "ERR_TIMEOUT_EXCEEDED",
            f"Операция «{what}» превысила лимит {timeout} c и была остановлена.",
            level=4,
            rule=f"timeout:{what}",
        )
    return result, (time.perf_counter() - started) * 1000
