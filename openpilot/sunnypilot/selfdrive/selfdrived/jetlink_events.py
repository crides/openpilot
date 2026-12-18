"""
Ported from zoompilot's accelerator_events (MIT License).

jetlink's swap events (jetlink/openpilot/events.py says why each one is there) read off this fork's
messages, raised as this fork's events. The big model joins mid-drive over the link and can leave again:
the driver is told, and the errors a switch causes are held. An enable inside the no-entry second is not
lost: cruise is refused and pressed again after the chime. With no jetlink on the device there are none.
"""
import openpilot.cereal.messaging as messaging
from openpilot.cereal import custom
from openpilot.common.realtime import DT_CTRL
from openpilot.selfdrive.selfdrived.events import Events, EventName
from openpilot.selfdrive.selfdrived.events_ic import EventNameIC, EventsIC
from openpilot.sunnypilot import jetlink_adapter
from openpilot.sunnypilot.selfdrive.selfdrived.events import EventsSP

EventNameSP = custom.OnroadEventSP.EventName


class JetlinkEvents:
  # the link is optional: its owner exiting costs the big model, never engagement
  OPTIONAL_PROCESSES = frozenset({jetlink_adapter.OWNER})

  def __init__(self):
    # jetlink's tracker, behind the hooks' net; None without jetlink
    self.swap = jetlink_adapter.swap_events(DT_CTRL)

  @property
  def settling(self) -> bool:
    """Within a second of the big model swapping in or handing back."""
    return self.swap is not None and self.swap.settling

  def update(self, sm: messaging.SubMaster, in_control: bool, events: Events, events_sp: EventsSP, events_ic: EventsIC) -> None:
    """`in_control`: openpilot or MADS is engaged, MADS even while its lateral is paused, the rule the
    adapter's swap gate waits on (Adapter.engaged). The big model's state comes from modeld's runtime record."""
    if self.swap is None:
      return
    model_ok = sm.alive['modelV2'] and sm.valid['modelV2']
    flags = self.swap.update(model_ok, model_ok and sm['modelV2'].big, in_control)
    if flags.offer:
      events_ic.add(EventNameIC.bigModelAvailable)
    if flags.link_lost:
      events_ic.add(EventNameIC.bigModelLinkLost)
    if flags.no_entry or flags.chime:
      # the native block's chime on the swap waits for the end of the second, when it means the driver can engage
      events_sp.remove(EventNameSP.bigModelReady)
    if flags.no_entry:
      # upstream's no-entry for a big model that is not ready to drive. Native, as the state machine reads native events
      events.add(EventName.bigModelLoading)
    if flags.chime:
      events_sp.add(EventNameSP.bigModelReady)
