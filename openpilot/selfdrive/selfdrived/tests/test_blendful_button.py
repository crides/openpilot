"""The distance button as selfdrived runs it after the zoompilot + infiniteCable merge: selfdrived_zp's
update first (its long press switches Set Speed Assist), then _update_distance_button, which steps the
personality on a release through the threaded writer when selfdrived_zp says that release steps it.
ic2's 1 s Blendful toggle is gone from the button; the Blendful alerts stay for the settings toggle."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from openpilot.cereal import custom, messaging
from opendbc.car import structs
from openpilot.selfdrive.selfdrived.events import Alert, ET, EventName
from openpilot.selfdrive.selfdrived.selfdrived import ButtonType, SelfdriveD
from openpilot.sunnypilot.selfdrive.car.tests.fakes import FakeParams
from openpilot.sunnypilot.selfdrive.selfdrived.events import EVENTS_SP
from openpilot.sunnypilot.selfdrive.selfdrived.selfdrived_zp import DISTANCE_LONG_PRESS, SelfdrivedZP


def car_state_sp():
  msg = messaging.new_message('carStateSP').carStateSP
  msg.zoompilot.stockEcu = "notNeeded"
  return msg


class TestDistanceButton(unittest.TestCase):
  def setUp(self, op_long=True):
    self.selfdrive = SelfdriveD.__new__(SelfdriveD)
    self.selfdrive.CP = SimpleNamespace(openpilotLongitudinalControl=op_long)
    self.selfdrive.sm = Mock(frame=0)
    self.selfdrive.distance_button_pressed_frame = None
    self.params = FakeParams(ExperimentalModeSetSpeed=False)
    self.selfdrive.params = self.params
    self.selfdrive.selfdrived_zp = SelfdrivedZP(structs.CarParams(openpilotLongitudinalControl=op_long), self.params)
    self.change_personality = Mock()
    self.selfdrive._change_personality = self.change_personality
    self.events, self.events_sp = [], []
    self.selfdrive.events = Mock(add=self.events.append)
    self.selfdrive.events_sp = Mock(add=self.events_sp.append)
    self.icbm = Mock()

  def tick(self, frame, pressed=None, valid=True):
    self.selfdrive.sm.frame = frame
    CS = messaging.new_message('carState').carState
    CS.canValid = valid
    CS.cruiseState.available = True
    CS.buttonEvents = [] if pressed is None else [{'type': ButtonType.gapAdjustCruise, 'pressed': pressed}]
    self.selfdrive.selfdrived_zp.update(CS, car_state_sp(), self.selfdrive.events, self.selfdrive.events_sp, self.icbm, 1)
    self.selfdrive._update_distance_button(CS)

  def hold(self, frames):
    self.tick(0, True)
    for f in range(1, frames):
      self.tick(f)
    self.tick(frames, False)

  def test_short_press_changes_personality(self):
    self.hold(10)
    self.change_personality.assert_called_once_with()
    self.assertEqual(self.events, [EventName.personalityChanged])

  def test_long_press_switches_speed_assist_not_personality(self):
    self.hold(DISTANCE_LONG_PRESS + 60)  # past both the zoompilot and the old ic2 thresholds
    self.change_personality.assert_not_called()
    self.assertTrue(self.params.get_bool("ExperimentalModeSetSpeed"))
    self.assertFalse(self.params.get_bool("Blendful"))

  def test_press_after_a_long_press_steps_again(self):
    self.hold(DISTANCE_LONG_PRESS + 10)
    self.hold(10)
    self.change_personality.assert_called_once_with()

  def test_stock_long_never_steps(self):
    self.setUp(op_long=False)
    self.hold(10)
    self.change_personality.assert_not_called()

  def test_invalid_can_cancels_the_press(self):
    self.tick(0, True)
    self.tick(5, valid=False)
    self.tick(10, False)
    self.change_personality.assert_not_called()

  def test_release_without_press_is_ignored(self):
    self.tick(0, False)
    self.change_personality.assert_not_called()

  def test_blendful_alerts_stay_silent_status_messages(self):
    for event, text in ((custom.OnroadEventSP.EventName.blendfulEnabled, "Blendful ON"),
                        (custom.OnroadEventSP.EventName.blendfulDisabled, "Blendful OFF")):
      alert = EVENTS_SP[event][ET.PERMANENT]
      assert isinstance(alert, Alert)
      self.assertEqual(alert.alert_text_1, text)
      self.assertEqual(alert.audible_alert, 0)
