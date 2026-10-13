"""One Chrome automation at a time (QR login OR search)."""
import threading

BROWSER_LOCK = threading.Lock()
