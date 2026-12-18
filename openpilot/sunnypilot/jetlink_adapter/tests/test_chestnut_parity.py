"""
Copyright (c) 2026-, Zeph Leggett.

Ported from zoompilot (MIT License).

A chestnut on this branch behaves as it does on sunnypilot, except where
zoompilot does it better: the link stays off beside it, its failure is
upstream's own event and text. (zoompilot also keeps a pick whose files are
missing while the Default drives; this fork keeps sunnypilot's reset there.)
"""
from __future__ import annotations

from unittest import mock

from jetlink.comma import gadget

from openpilot.common.params import Params
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.selfdrived.events import EVENTS, ET, EventName
from openpilot.sunnypilot import jetlink_adapter

REF = 'b' * 40


class TestAlert(OpenpilotTestCase):
  def test_a_chestnut_is_told_to_restart_as_upstream_says(self):
    # only a chestnut raises it; an accelerator's loss is bigModelLinkLost,
    # a warning with the small model driving on (accelerator_events)
    alert = EVENTS[EventName.bigModelFailed][ET.PERMANENT]
    self.assertEqual(alert.alert_text_2, "Restart the car to retry,\nsmall model is still available")


class TestLinkStaysOff(OpenpilotTestCase):
  """Through the adapter, as manager, hardwared and the UI ask, with the link set
  to USB and a gadget that cannot come up."""

  def setUp(self):
    super().setUp()
    Params().put(jetlink_adapter.KEYS.link, jetlink_adapter.MODES.index('usb'), block=True)
    for p in (mock.patch.object(gadget, 'gadget_error', return_value='not set up'),
              mock.patch.object(jetlink_adapter, '_hooks', None)):
      p.start()
      self.addCleanup(p.stop)

  def fitted(self, chestnut: bool):
    jetlink_adapter._hooks = None   # a process of its own: the bus walk is cached
    return mock.patch('openpilot.selfdrive.modeld.helpers.chestnut_present', return_value=chestnut)

  def test_the_setting_on_beside_a_chestnut_is_off(self):
    with self.fitted(True):
      self.assertFalse(jetlink_adapter.should_run(False, None, None))
      status = jetlink_adapter.status()
      self.assertFalse(status.enabled or status.ready)
      self.assertIsNone(status.reason)
      self.assertIsNone(jetlink_adapter.reason())
      # jetlink's own answer too, had modeld missed the chestnut
      self.assertFalse(jetlink_adapter.prepare(False))

  def test_without_one_the_setting_decides(self):
    with self.fitted(False):
      self.assertTrue(jetlink_adapter.should_run(False, None, None))
      self.assertEqual(jetlink_adapter.reason(), 'not set up')
      self.assertEqual(jetlink_adapter.status().reason, 'not set up')

  def test_the_bus_walk_is_cached(self):
    with self.fitted(True) as probe:
      for _ in range(5):
        jetlink_adapter.should_run(False, None, None)
        jetlink_adapter.status()
    self.assertEqual(probe.call_count, 1)

