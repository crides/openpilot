"""
Ported from zoompilot (MIT License).

jetlinkd's managed process: a PythonProcess that manager starts again after it dies.
"""
import time

from openpilot.common.swaglog import cloudlog
from openpilot.system.manager.process import PythonProcess

from openpilot.sunnypilot import jetlink_adapter


class RestartingPythonProcess(PythonProcess):
  """A PythonProcess that manager starts again after it dies: start() leaves
  a proc that has exited in place for good. For jetlinkd, which holds the USB
  gadget for as long as the link is on; jetlink's owner adopts what a dead
  one left and holds a crash loop back itself.

  One that dies within QUICK_DEATH of its start never got that far (an
  import error, a raise before the owner's loop, a second owner stepping
  aside for a live one), so the next start waits BACKOFF, doubling to
  BACKOFF_MAX, rather than forking manager twice a second for a whole drive.
  One that ran longer is started again on the next loop, and so is one that
  manager itself stopped (shutting_down) but had not reaped yet."""
  QUICK_DEATH = 10.0
  BACKOFF = 10.0
  BACKOFF_MAX = 300.0

  def __init__(self, *args, **kwargs):
    super().__init__(*args, **kwargs)
    self.started_at = 0.0
    self.backoff = 0.0
    self.next_start = 0.0

  def now(self) -> float:
    return time.monotonic()

  def start(self) -> None:
    now = self.now()
    if self.proc is not None and self.proc.exitcode is not None:
      if self.shutting_down:
        pass  # manager asked for this exit (a non-blocking stop): not a crash
      elif now - self.started_at < self.QUICK_DEATH:
        self.backoff = min(self.BACKOFF_MAX, 2 * self.backoff or self.BACKOFF)
        self.next_start = now + self.backoff
        cloudlog.warning(f"{self.name} died {now - self.started_at:.1f} s after it started, starting it again in {self.backoff:.0f} s")
      else:
        self.backoff = 0.0
      self.stop()  # reaps it, logs the exit code and clears proc
    if self.proc is None:
      if now < self.next_start:
        return
      self.started_at = now
    super().start()


def jetlinkd() -> RestartingPythonProcess:
  """The resident gadget owner. Runs onroad too: it holds the USB gadget open for as long as the link
  is enabled; a gadget whose owner exits leaves the bus at every ignition edge."""
  return RestartingPythonProcess(jetlink_adapter.OWNER, jetlink_adapter.__name__, jetlink_adapter.should_run)
