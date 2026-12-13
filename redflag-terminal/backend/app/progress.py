"""Stage timings for the last full run on this server (diagnostics only)."""
import time

T0 = [time.time()]
LOG = []


def start(label):
    T0[0] = time.time()
    LOG.clear()
    LOG.append((0.0, label))


def mark(msg):
    LOG.append((round(time.time() - T0[0], 1), msg))
    del LOG[:-200]
