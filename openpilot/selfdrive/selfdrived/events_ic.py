from openpilot.cereal import custom, log
from opendbc.car.structs import car
from openpilot.sunnypilot.selfdrive.selfdrived.events_base import (
  ET, Alert, AlertCallbackType, EventsBase, ImmediateDisableAlert, NoEntryAlert, NormalPermanentAlert, Priority,
)


EventNameIC = custom.OnroadEventIC.EventName
EVENT_NAME_IC = {value: name for name, value in EventNameIC.schema.enumerants.items()}
AlertSize = log.SelfdriveState.AlertSize
AlertStatus = log.SelfdriveState.AlertStatus
AudibleAlert = log.SelfdriveState.AudibleAlert
VisualAlert = car.CarControl.HUDControl.VisualAlert


class EventsIC(EventsBase):
  def __init__(self):
    super().__init__()
    self.event_counters = dict.fromkeys(EVENTS_IC, 0)

  def get_events_mapping(self) -> dict[int, dict[str, Alert | AlertCallbackType]]:
    return EVENTS_IC

  def get_event_name(self, event: int) -> str:
    return EVENT_NAME_IC[event]

  def get_event_msg_type(self):
    return custom.OnroadEventIC.Event


EVENTS_IC: dict[int, dict[str, Alert | AlertCallbackType]] = {
  EventNameIC.steerFaultWarning: {
    ET.WARNING: Alert(
      "Steering Fault May Be Imminent",
      "",
      AlertStatus.userPrompt, AlertSize.small,
      Priority.LOW, VisualAlert.steerRequired, AudibleAlert.prompt, 1.8),
  },
  EventNameIC.dashcamModeRadDisEngOn: {
    ET.PERMANENT: NormalPermanentAlert("Dashcam Mode - Radar Deactivation Failed",
                                       "Engine is running. Retry during ignition.",
                                       priority=Priority.LOWEST),
  },
  EventNameIC.radarDisableFailed: {
    ET.NO_ENTRY: NoEntryAlert("Radar Deactivation Failed"),
    ET.IMMEDIATE_DISABLE: ImmediateDisableAlert("Radar Deactivation Failed"),
    ET.PERMANENT: Alert(
      "Radar Deactivation Failed",
      "Retry during ignition",
      AlertStatus.userPrompt, AlertSize.mid,
      Priority.HIGH, VisualAlert.none, AudibleAlert.warningImmediateSystem, .1),
  },

  # jetlink (from zoompilot): a big model ready while something is in control. It swaps in only when nothing is,
  # so the next engagement after a full disengage drives it. Raised for 3 s (jetlink_events)
  EventNameIC.bigModelAvailable: {
    ET.PERMANENT: Alert(
      "Big Model Ready",
      "Re-engage to switch",
      AlertStatus.normal, AlertSize.mid,
      Priority.LOW, VisualAlert.none, AudibleAlert.prompt, .2),
  },

  # jetlink: the link lost or too slow while engaged. The small model drives on from a reset history and nothing
  # disengages, so it says what happened rather than TAKE CONTROL. Raised for 5 s (jetlink_events)
  EventNameIC.bigModelLinkLost: {
    ET.WARNING: Alert(
      "Big Model Lost",
      "Using small model",
      AlertStatus.userPrompt, AlertSize.mid,
      Priority.MID, VisualAlert.steerRequired, AudibleAlert.warningSoft, .2),
  },
}
