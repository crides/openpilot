"""StopGap: the gap the car stopped at, as the MPC's stopping distance for the launch."""
import itertools
import unittest
from types import SimpleNamespace

import numpy as np

from openpilot.cereal import log
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.controls.lib.drive_helpers import CONTROL_N, get_accel_from_plan, should_stop
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import STOP_DISTANCE, LongitudinalMpc, T_IDXS as T_IDXS_MPC
from openpilot.selfdrive.modeld.constants import ModelConstants
from openpilot.sunnypilot.selfdrive.controls.lib.stop_gap import DECAY_T, MAX_SPEED, StopGap

CONTROL_N_T_IDX = ModelConstants.T_IDXS[:CONTROL_N]
# the model's lead acceleration over LEAD_T_IDXS as logged at a launch: it sees the lead go
MODEL_LEAD_A = [0.7, 1.6, 1.25, 0.9, 0.6, 0.4]


def lead(d_rel=3.0, v_lead=0.0, a_lead=0.0, track=7, present=True):
  return SimpleNamespace(present=present, dRel=d_rel, vLead=v_lead, aLeadK=a_lead, aLeadTau=1.5, modelProb=1.0, radarTrackId=track,
                         yRel=0.0, vRel=v_lead, radar=True)


class TestStopGap(unittest.TestCase):
  def test_stopped_short_of_the_stop_distance(self):
    sg = StopGap()
    self.assertAlmostEqual(sg.update(True, True, 0.0, lead(3.0)), STOP_DISTANCE - 3.0)
    # the lead moving off doesn't shrink it before we go
    self.assertAlmostEqual(sg.update(True, True, 0.0, lead(3.4, 0.5)), STOP_DISTANCE - 3.0)
    # creeping closer does
    self.assertAlmostEqual(sg.update(True, True, 0.0, lead(2.5)), STOP_DISTANCE - 2.5)

  def test_none_past_the_stop_distance(self):
    self.assertEqual(StopGap().update(True, True, 0.0, lead(8.0)), 0.0)

  def test_only_for_the_lead_we_stopped_behind(self):
    sg = StopGap()
    sg.update(True, True, 0.0, lead(3.0, track=7))
    self.assertGreater(sg.offset_for(lead(3.0, track=7)), 0.0)
    self.assertEqual(sg.offset_for(lead(3.0, track=8)), 0.0)
    self.assertEqual(sg.offset_for(lead(3.0, track=7, present=False)), 0.0)
    # another car in front of us: a new gap, not the old offset
    self.assertAlmostEqual(sg.update(True, True, 0.0, lead(5.0, track=8)), STOP_DISTANCE - 5.0)

  def test_fades_out_once_moving(self):
    sg = StopGap()
    start = sg.update(True, True, 0.0, lead(2.0))
    steps = round(DECAY_T / DT_MDL)
    offsets = [sg.update(True, False, 1.0, lead(2.5, 1.0)) for _ in range(steps + 1)]
    self.assertTrue(all(a >= b for a, b in itertools.pairwise(offsets)))
    self.assertAlmostEqual(offsets[steps // 2 - 1], start / 2, delta=0.1)
    self.assertEqual(offsets[-1], 0.0)

  def test_gone_above_max_speed_or_when_disengaged_or_lead_lost(self):
    for args in ((True, False, MAX_SPEED + 0.1, lead(4.0, 5.0)), (False, True, 0.0, lead(3.0)), (True, True, 0.0, lead(present=False))):
      sg = StopGap()
      sg.update(True, True, 0.0, lead(3.0))
      self.assertEqual(sg.update(*args), 0.0, args)

  def test_never_from_driving(self):
    self.assertEqual(StopGap().update(True, False, 3.0, lead(3.0)), 0.0)


class TestLaunch(unittest.TestCase):
  """The MPC behind a lead we stopped 2 m from: held while it stands, released as radar sees it move."""

  @staticmethod
  def mpc_accel(mpc, radar_lead, offset):
    model = SimpleNamespace(leadsV3=[SimpleNamespace(a=MODEL_LEAD_A)] * 2)
    radarstate = SimpleNamespace(leadOne=radar_lead, leadTwo=radar_lead)  # radard's leadTwo is often the same car
    mpc.set_weights(False, personality=log.LongitudinalPersonality.standard)
    mpc.set_cur_state(0.0, 0.0)
    mpc.update(model, radarstate, personality=log.LongitudinalPersonality.standard, lead_offsets=(offset, offset))
    v = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, mpc.v_solution)
    a = np.interp(CONTROL_N_T_IDX, T_IDXS_MPC, mpc.a_solution)
    return get_accel_from_plan(v, a, CONTROL_N_T_IDX, action_t=0.3 + DT_MDL)

  def test_a_standing_lead_holds_us(self):
    mpc, sg = LongitudinalMpc(), StopGap()
    for _ in range(100):
      off = sg.update(True, True, 0.0, lead(2.0))
      self.assertTrue(should_stop(0.0, self.mpc_accel(mpc, lead(2.0), off)))

  def test_released_as_it_moves_off(self):
    mpc_old, mpc_new, sg = LongitudinalMpc(), LongitudinalMpc(), StopGap()
    for _ in range(20):  # standing, as the 20 Hz loop warm-starts the solver
      off = sg.update(True, True, 0.0, lead(1.94))
      self.mpc_accel(mpc_new, lead(1.94), off)
      self.mpc_accel(mpc_old, lead(1.94), 0.0)
    # radar as logged in a launch from 1.94 m, the first 0.6 s of the lead moving off (dRel, vLead, aLeadK, 20 Hz)
    launch = [(1.94, 0.25, 0.07), (1.94, 0.25, 0.13), (1.94, 0.25, 0.17), (1.94, 0.25, 0.21), (1.94, 0.25, 0.23),
              (2.00, 0.25, 0.25), (2.00, 0.25, 0.26), (2.00, 0.25, 0.26), (2.00, 0.25, 0.26), (2.06, 0.25, 0.26),
              (2.06, 0.25, 0.25), (2.06, 0.25, 0.24)]
    released_new = released_old = False
    for d_rel, v_lead, a_lead in launch:
      moving = lead(d_rel, v_lead, a_lead)
      off = sg.update(True, True, 0.0, moving)
      released_new |= not should_stop(0.0, self.mpc_accel(mpc_new, moving, off))
      released_old |= not should_stop(0.0, self.mpc_accel(mpc_old, moving, 0.0))
    self.assertTrue(released_new)
    self.assertFalse(released_old)  # without: logged 1.2 s after these frames


if __name__ == '__main__':
  unittest.main()
