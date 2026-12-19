"""
The gap the car actually stopped at, behind a lead, as the MPC's stopping distance for the launch.

The MPC keeps STOP_DISTANCE (6 m) to a stopped lead, and its model/radar fusion falls back to the radar-only
lead within that distance. A car that stops closer than that (MQBevo hands the final approach to the car and
stops 2-4.5 m behind) then waits at every launch for the lead to pull ahead to 6 m, with the fusion off. While
stopped behind a lead, its radar distance reads farther by what the stop fell short of STOP_DISTANCE: the
gap the car stopped at is the MPC's stopping distance, and the lead moving off is a launch at once.

Only for the lead the car stopped behind (its radar track: radard's leadTwo is often the same car, matched
from the model's second lead), and only until it is moving: then the offset fades
out over DECAY_T, or at once above MAX_SPEED, so the following distance comes back without a brake jab.
"""
from openpilot.common.realtime import DT_MDL
from openpilot.selfdrive.controls.lib.longitudinal_mpc_lib.long_mpc import STOP_DISTANCE

DECAY_T = 2.0  # s for the offset to fade out once moving
MAX_SPEED = 5.0  # m/s above which there is no offset


class StopGap:
  def __init__(self, dt: float = DT_MDL):
    self.dt = dt
    self.offset = 0.0
    self._gap: float | None = None  # the closest the lead was while we stood
    self._track: int | None = None
    self._fade = 0.0  # m/s the offset fades at, set when we start moving

  def reset(self) -> None:
    self.offset = 0.0
    self._gap = None
    self._track = None
    self._fade = 0.0

  def update(self, active: bool, standstill: bool, v_ego: float, lead) -> float:
    """lead: radarState.leadOne. Returns the metres to add to its distance."""
    if not active or not lead.present or (self._track is not None and lead.radarTrackId != self._track):
      self.reset()
      if not active or not lead.present:
        return self.offset

    if standstill:
      # the closest the lead came while we stood: a lead moving off doesn't shrink the offset before we go
      self._gap = lead.dRel if self._gap is None else min(self._gap, lead.dRel)
      self._track = lead.radarTrackId
      self.offset = max(0.0, STOP_DISTANCE - self._gap)
      self._fade = self.offset / DECAY_T
    elif self._gap is not None:
      self.offset = 0.0 if v_ego > MAX_SPEED else max(0.0, self.offset - self._fade * self.dt)
      if self.offset == 0.0:
        self.reset()

    return self.offset

  def offset_for(self, lead) -> float:
    """The offset for a radarState lead: only the car we stopped behind gets it."""
    return self.offset if self._track is not None and lead.present and lead.radarTrackId == self._track else 0.0
