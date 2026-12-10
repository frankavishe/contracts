"""Optional hooks a long stage calls so a caller can show progress and ask it to stop."""

from collections.abc import Callable

Progress = Callable[[int, int], None]  # (done, total)
ShouldStop = Callable[[], bool]
