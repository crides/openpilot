"""
The sunnylink settings schema (sunnypilot/sunnylink/settings_ui.json) for the comma 4's settings.

sunnylink describes every setting it offers: its param, title, description, widget, options, and the rules
for when it applies (offroad only, not engaged, a car capability, another param). The comma 4's panels are
built from the same file, so a setting looks and gates the same on both, and a setting sunnypilot adds shows
up here with it.

No raylib here: the rules and the page layout are plain data, tested without a screen.
"""
from __future__ import annotations

import json
import math
import operator
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from openpilot.common.params import Params, ParamKeyType
from openpilot.common.swaglog import cloudlog

SCHEMA_PATH = Path(__file__).resolve().parents[4] / 'sunnypilot' / 'sunnylink' / 'settings_ui.json'

# sunnylink pages whose comma 4 panel already exists: their settings join that panel, the rest get one of their own
MERGED_PAGES = {'toggles': 'driving', 'device': 'device', 'software': 'software', 'developer': 'developer', 'models': 'models'}

# sunnylink settings the comma 4 already has a control for, in the panel named. They stay as they are
# (selfdrive/ui/sunnypilot/tests/test_mici_sunnylink_settings.py holds this to the panels' sources)
ON_COMMA = {
  'OpenpilotEnabledToggle': 'driving', 'IsLdwEnabled': 'driving', 'AlwaysOnDM': 'driving', 'IsMetric': 'device',
  'RecordFront': 'device', 'RecordAudio': 'device', 'OffroadMode': 'settings',
  'AdbEnabled': 'developer', 'SshEnabled': 'developer', 'JoystickDebugMode': 'developer', 'AlphaLongitudinalEnabled': 'developer',
  'NavigationEnabled': 'developer', 'ShowDebugInfo': 'developer', 'LateralManeuverMode': 'developer',
  'LongitudinalManeuverMode': 'developer', 'LongitudinalPersonality': 'driving',
  'Blendful': 'models', 'CameraOffset': 'models',
}

UNIT_SHORT = {'second': 's', 'seconds': 's', 'meters': 'm', 'meter': 'm'}

PARAM_TTL = 0.5   # s a rule's param read is reused: the rules run every frame, for every item shown
CAPS_TTL = 5.0    # s the car's capabilities are reused: they change with a new car, not while a panel is open


def load_schema(path: Path = SCHEMA_PATH) -> dict:
  with open(path) as f:
    return json.load(f)


# *** rules ***

def same(value, expected) -> bool:
  """A param or capability against a rule's value, as sunnylink compares them."""
  if isinstance(expected, bool):
    return bool(value) == expected
  if value is None:
    return expected in (None, '')
  if isinstance(expected, (int, float)) and not isinstance(value, bool):
    try:
      return math.isclose(float(value), float(expected), abs_tol=1e-6)
    except (TypeError, ValueError):
      return False
  return str(value) == str(expected)


_COMPARE = {'>': operator.gt, '>=': operator.ge, '<': operator.lt, '<=': operator.le, '==': operator.eq, '!=': operator.ne}


class RuleContext:
  """What the rules read: params, the car's capabilities, offroad and engaged. Cached, as rules run every frame."""

  def __init__(self, params: Params | None = None, offroad: Callable[[], bool] = lambda: True,
               engaged: Callable[[], bool] = lambda: False, capabilities: Callable[[Params], dict] | None = None,
               clock: Callable[[], float] = time.monotonic):
    self.params = params or Params()
    self._offroad = offroad
    self._engaged = engaged
    self._capabilities = capabilities
    self._clock = clock
    self._param_cache: dict[str, tuple[float, object]] = {}
    self._caps: dict | None = None
    self._caps_t = -math.inf
    self._unknown: set[str] = set()

  def invalidate(self) -> None:
    self._param_cache.clear()
    self._caps_t = -math.inf

  def param(self, key: str):
    now = self._clock()
    hit = self._param_cache.get(key)
    if hit is not None and now - hit[0] < PARAM_TTL:
      return hit[1]
    try:
      value = self.params.get(key, return_default=True)
    except Exception:
      value = None
    self._param_cache[key] = (now, value)
    return value

  def caps(self) -> dict:
    now = self._clock()
    if self._caps is None or now - self._caps_t >= CAPS_TTL:
      try:
        if self._capabilities is None:
          from openpilot.sunnypilot.sunnylink.capabilities import generate_capabilities
          self._capabilities = generate_capabilities
        self._caps = self._capabilities(self.params)
      except Exception:
        cloudlog.exception("settings: capabilities failed")
        self._caps = self._caps or {}
      self._caps_t = now
    return self._caps

  def offroad(self) -> bool:
    return bool(self._offroad())

  def engaged(self) -> bool:
    return bool(self._engaged())

  def check(self, rules: list | None) -> bool:
    return all(self.evaluate(rule) for rule in rules or ())

  def evaluate(self, rule: dict) -> bool:
    kind = rule.get('type')
    if kind == 'offroad_only':
      return self.offroad()
    if kind == 'not_engaged':
      return not self.engaged()
    if kind == 'param':
      return same(self.param(rule['key']), rule.get('equals'))
    if kind == 'param_compare':
      try:
        return _COMPARE[rule['op']](float(self.param(rule['key'])), float(rule['value']))
      except (KeyError, TypeError, ValueError):
        return False
    if kind == 'capability':
      return same(self.caps().get(rule['field']), rule.get('equals'))
    if kind == 'not':
      return not self.evaluate(rule['condition'])
    if kind == 'any':
      return any(self.evaluate(r) for r in rule.get('conditions', ()))
    if kind == 'all':
      return all(self.evaluate(r) for r in rule.get('conditions', ()))
    # a rule this build does not know: let the setting through, once logged
    if kind not in self._unknown:
      self._unknown.add(str(kind))
      cloudlog.warning(f"settings: unknown rule type {kind}")
    return True


# *** page layout ***

@dataclass
class Item:
  """One setting: a schema item, with the rules of the sections and items it sits under."""
  spec: dict
  enablement: list = field(default_factory=list)
  visibility: list = field(default_factory=list)
  section: str = ''

  @property
  def title(self) -> str:
    """sunnylink's title; a one-word one ('Vision') says what it is with its section's ('Smart Cruise Control')."""
    title = self.spec['title']
    return f"{self.section}: {title}" if self.section and len(title.split()) == 1 else title

  @property
  def key(self) -> str:
    return self.spec['key']

  @property
  def widget(self) -> str:
    return self.spec['widget']


@dataclass
class SubPanel:
  spec: dict
  items: list[Item]
  enablement: list = field(default_factory=list)
  visibility: list = field(default_factory=list)

  @property
  def label(self) -> str:
    return self.spec['label']

  @property
  def trigger(self) -> list:
    condition = self.spec.get('trigger_condition')
    return [condition] if condition else []


@dataclass
class Page:
  id: str
  label: str
  entries: list  # Item | SubPanel, in the schema's order


def shown_on_comma(spec: dict) -> bool:
  """Whether the comma 4 gets a control for this item: not one it has already, nor sunnylink's read-only ones."""
  return spec['key'] not in ON_COMMA and spec['widget'] != 'info' and not spec.get('blocked')


def _items(specs: list, enablement: list, visibility: list, section: str = '') -> list[Item]:
  out = []
  for spec in specs:
    item_en = enablement + list(spec.get('enablement') or [])
    item_vis = visibility + list(spec.get('visibility') or [])
    if shown_on_comma(spec):
      out.append(Item(spec, item_en, item_vis, section))
    # an item's sub-items follow it, gated by their own rules and those above the parent
    out += _items(spec.get('sub_items') or [], enablement, item_vis, section)
  return out


def page_entries(sections: list) -> list:
  entries: list = []
  for section in sections:
    enablement = list(section.get('enablement') or [])
    visibility = list(section.get('visibility') or [])
    title = section.get('title') or ''
    entries += _items(section.get('items') or [], enablement, visibility, title)
    for sub in section.get('sub_panels') or []:
      sub_items = _items(sub.get('items') or [], enablement, visibility, title)
      if sub_items:
        entries.append(SubPanel(sub, sub_items, enablement, visibility))
  return entries


def pages(schema: dict) -> dict[str, Page]:
  out = {}
  for panel in sorted(schema['panels'], key=lambda p: p.get('order', 0)):
    out[panel['id']] = Page(panel['id'], panel['label'], page_entries(panel['sections']))
  return out


def vehicle_pages(schema: dict) -> dict[str, Page]:
  """Brand -> its settings, as sunnylink's vehicle page shows them."""
  return {brand: Page(f'vehicle_{brand}', spec.get('title', brand), page_entries([spec]))
          for brand, spec in (schema.get('vehicle_settings') or {}).items()}


def item_keys(entries: list) -> list[str]:
  keys = []
  for entry in entries:
    keys += [i.key for i in entry.items] if isinstance(entry, SubPanel) else [entry.key]
  return keys


# *** values ***

def unit_label(unit, metric: bool) -> str:
  if isinstance(unit, dict):
    unit = unit.get('metric' if metric else 'imperial', '')
  return UNIT_SHORT.get(unit or '', unit or '')


def decimals(step: float) -> int:
  """Digits a step needs: 1 -> 0, 0.1 -> 1, 0.05 -> 2."""
  for digits in range(4):
    if math.isclose(round(step, digits), step, abs_tol=1e-9):
      return digits
  return 4


def param_type(params: Params, key: str) -> ParamKeyType | None:
  try:
    return params.get_type(key)
  except Exception:
    return None


def write_param(params: Params, key: str, value) -> None:
  """A setting's value, in its param's type. '' is no value: the param's default. Blocking, as the stock
  toggles write: a read right after (the rules, the control's own refresh) sees it."""
  if value == '' or value is None:
    params.remove(key)
    return
  kind = param_type(params, key)
  if kind == ParamKeyType.BOOL:
    params.put_bool(key, bool(value), block=True)
  elif kind == ParamKeyType.INT:
    params.put(key, int(value), block=True)
  elif kind == ParamKeyType.FLOAT:
    params.put(key, float(value), block=True)
  else:
    params.put(key, value if isinstance(value, str) else str(value), block=True)


def read_bool(params: Params, key: str) -> bool:
  try:
    return bool(params.get(key, return_default=True))
  except Exception:
    return False


def selected_option(options: list[dict], value) -> dict | None:
  return next((o for o in options if same(value, o['value'])), None)


def title_suffix(spec: dict, ctx: RuleContext) -> str:
  suffix = spec.get('title_param_suffix')
  if not suffix:
    return ''
  value = ctx.param(suffix['param'])
  key = 'true' if value is True else 'false' if value is False else str(value)
  return suffix.get('values', {}).get(key, '')


def description(spec: dict) -> str:
  parts = [spec.get('description') or '']
  if spec.get('details'):
    parts.append(spec['details'])
  if spec.get('needs_onroad_cycle'):
    parts.append('Takes effect at the next drive.')
  return ' '.join(p.strip() for p in parts if p)
