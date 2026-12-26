"""What the application writes its log file with."""
import logging
from logging.handlers import WatchedFileHandler


class LogFileHandler(WatchedFileHandler):
    """A rotation, by this process or the other, moves the file away: only kept open, it would
    go on being written under its new name."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            super().emit(record)
        except OSError:  # Its folder is gone, or refuses a new file: whoever logs goes on.
            self.handleError(record)
