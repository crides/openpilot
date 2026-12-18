"""
Ported from zoompilot's ui_state_zp (MIT License).

Jetlink's say in the UI state: its status snapshot, the USB port it holds, and the chestnut icon, which is the
link's while no chestnut is fitted. Mixed into UIStateSP.
"""
from openpilot.sunnypilot import jetlink_adapter


class UIStateJetlink:
  def __init__(self):
    # jetlink's snapshot (jetlink.openpilot.Status) from the params pass; None with a chestnut fitted or no jetlink
    self.jetlink = None
    # Jetlink holds the USB port, so ADB is off and its toggle greyed out
    self.adb_blocked: bool = False
    # deviceState's chestnutPresent, copied in update() for the params thread
    self._device_chestnut_present: bool = False
    # the joining model's state from modeld's runtime record (no message carries it on this fork)
    self._jetlink_model_state: str = 'none'

  def update_jetlink(self) -> None:
    # read where sm is updated, so the params thread never touches a message
    self._device_chestnut_present = bool(self.sm['deviceState'].chestnutPresent)

  def update_params_jetlink(self) -> None:
    # on the 5 Hz params pass, not per frame in a layout; a fitted chestnut owns chestnut_state
    self.jetlink = None if self._device_chestnut_present else jetlink_adapter.status()
    runtime = jetlink_adapter.hooks().runtime() if self.jetlink is not None and self.started else None
    self._jetlink_model_state = str(getattr(runtime, 'state', None) or 'none')
    self._enforce_usb_port()
    # the Jetson configures the gadget ~25 s after a cold boot, after the one-shot usb_unknown decision;
    # recognising it late still clears "unknown"
    if (view := self.jetlink_view) is not None and view.present and self.usb_unknown:
      self.usb_unknown = False

  def cable_may_be_chestnut(self) -> bool:
    """Upstream takes a cable on the port at the onroad edge for a chestnut still enumerating; with Jetlink on
    it is the Jetson's or the phone's."""
    return jetlink_adapter.chestnut_cable(self.usb_connected)

  @property
  def jetlink_view(self):
    """jetlink's snapshot when the chestnut icon is the link's: no chestnut fitted, and something to show.
    Presence comes from jetlink: the comma is the gadget and enumerates nothing."""
    return self.jetlink if self.jetlink is not None and self.jetlink.shown else None

  def _jetlink_state(self, view):
    """ChestnutState for the link: progress and the records offroad, modelV2 and the runtime record onroad."""
    from openpilot.selfdrive.ui.ui_state import ChestnutState  # defined by the class that mixes this in
    model_seen = self.received_since_started("modelV2")
    running_big = self.sm.alive["modelV2"] and self.sm["modelV2"].big
    try:
      return ChestnutState(view.icon(self.started, model_seen, running_big, self._jetlink_model_state))
    except ValueError:
      return ChestnutState.DISCONNECTED

  def _enforce_usb_port(self) -> None:
    """ADB and Jetlink both need the comma's USB port: the link on turns ADB off, and the developer panels grey
    its toggle out. Here, not in the panels, so a link set from sunnylink counts too."""
    self.adb_blocked = self.jetlink is not None and self.jetlink.holds_port
    if self.adb_blocked and self.params.get_bool("AdbEnabled"):
      self.params.put_bool("AdbEnabled", False, block=True)
