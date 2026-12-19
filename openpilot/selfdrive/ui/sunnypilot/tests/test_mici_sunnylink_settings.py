"""
The comma 4's settings built from sunnylink's schema: every setting sunnylink offers has a control on the
comma (or is one it has already), and each is gated by the same rules.
"""
import re
import subprocess
import unittest
from pathlib import Path

from openpilot.common.params import Params, ParamKeyType
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.sunnypilot.mici import settings_schema as schema

UI_DIR = Path(schema.__file__).resolve().parents[2]
SCHEMA = schema.load_schema()
RULE_TYPES = {'offroad_only', 'not_engaged', 'param', 'param_compare', 'capability', 'not', 'any', 'all'}


def all_items(node, out=None):
  out = [] if out is None else out
  if isinstance(node, dict):
    if 'widget' in node and 'key' in node:
      out.append(node)
    for v in node.values():
      all_items(v, out)
  elif isinstance(node, list):
    for v in node:
      all_items(v, out)
  return out


def all_rules(node, out=None):
  out = [] if out is None else out
  if isinstance(node, dict):
    for key in ('enablement', 'visibility'):
      for rule in node.get(key) or []:
        out.append(rule)
    if 'trigger_condition' in node:
      out.append(node['trigger_condition'])
    for key in ('condition',):
      if key in node and isinstance(node[key], dict):
        out.append(node[key])
    for rule in node.get('conditions') or [] if isinstance(node.get('conditions'), list) else []:
      out.append(rule)
    for v in node.values():
      all_rules(v, out)
  elif isinstance(node, list):
    for v in node:
      all_rules(v, out)
  return out


class FakeClock:
  def __init__(self):
    self.t = 0.0

  def __call__(self):
    return self.t


class TestRules(OpenpilotTestCase):
  def setUp(self):
    self.params = Params()
    self.offroad = True
    self.engaged = False
    self.caps = {'has_longitudinal_control': True, 'brand': 'volkswagen'}
    self.clock = FakeClock()
    self.ctx = schema.RuleContext(self.params, offroad=lambda: self.offroad, engaged=lambda: self.engaged,
                                  capabilities=lambda p: dict(self.caps), clock=self.clock)

  def test_states(self):
    self.assertTrue(self.ctx.evaluate({'type': 'offroad_only'}))
    self.offroad = False
    self.assertFalse(self.ctx.evaluate({'type': 'offroad_only'}))
    self.assertTrue(self.ctx.evaluate({'type': 'not_engaged'}))
    self.engaged = True
    self.assertFalse(self.ctx.evaluate({'type': 'not_engaged'}))

  def test_params_and_compare(self):
    self.params.put_bool('Mads', True, block=True)
    self.params.put('AutoLaneChangeTimer', 2, block=True)
    self.assertTrue(self.ctx.evaluate({'type': 'param', 'key': 'Mads', 'equals': True}))
    self.assertTrue(self.ctx.evaluate({'type': 'param_compare', 'key': 'AutoLaneChangeTimer', 'op': '>', 'value': 0}))
    self.assertFalse(self.ctx.evaluate({'type': 'param_compare', 'key': 'AutoLaneChangeTimer', 'op': '<', 'value': 0}))

  def test_param_reads_are_cached_until_invalidated(self):
    self.params.put_bool('Mads', False, block=True)
    rule = {'type': 'param', 'key': 'Mads', 'equals': True}
    self.assertFalse(self.ctx.evaluate(rule))
    self.params.put_bool('Mads', True, block=True)
    self.assertFalse(self.ctx.evaluate(rule))
    self.clock.t += schema.PARAM_TTL
    self.assertTrue(self.ctx.evaluate(rule))
    self.params.put_bool('Mads', False, block=True)
    self.ctx.invalidate()
    self.assertFalse(self.ctx.evaluate(rule))

  def test_capabilities_and_logic(self):
    long_ = {'type': 'capability', 'field': 'has_longitudinal_control', 'equals': True}
    tesla = {'type': 'capability', 'field': 'brand', 'equals': 'tesla'}
    self.assertTrue(self.ctx.evaluate(long_))
    self.assertFalse(self.ctx.evaluate(tesla))
    self.assertTrue(self.ctx.evaluate({'type': 'not', 'condition': tesla}))
    self.assertTrue(self.ctx.evaluate({'type': 'any', 'conditions': [tesla, long_]}))
    self.assertFalse(self.ctx.evaluate({'type': 'all', 'conditions': [tesla, long_]}))
    self.assertFalse(self.ctx.evaluate({'type': 'capability', 'field': 'not_a_field', 'equals': True}))

  def test_unknown_rule_lets_the_setting_through(self):
    self.assertTrue(self.ctx.evaluate({'type': 'from_the_future'}))

  def test_every_rule_in_the_schema_is_known(self):
    kinds = {rule['type'] for rule in all_rules(SCHEMA)}
    self.assertEqual(kinds - RULE_TYPES, set())

  def test_the_whole_schema_evaluates(self):
    for rule in all_rules(SCHEMA):
      self.assertIsInstance(self.ctx.evaluate(rule), bool)


class TestLayout(OpenpilotTestCase):
  def test_every_setting_has_a_place(self):
    """Each sunnylink setting is a control on the comma: one it has, one built here, or one sunnylink shows only."""
    built = set()
    for page in list(schema.pages(SCHEMA).values()) + list(schema.vehicle_pages(SCHEMA).values()):
      built |= set(schema.item_keys(page.entries))
    for item in all_items(SCHEMA):
      placed = item['key'] in built or item['key'] in schema.ON_COMMA or item['widget'] == 'info' or item.get('blocked')
      self.assertTrue(placed, item['key'])

  def test_on_comma_settings_are_on_the_comma(self):
    """ON_COMMA's keys are still in the comma 4's panels: one dropped there would vanish from both."""
    files = subprocess.run(['rg', '-l', '--type', 'py', '.', str(UI_DIR / 'mici'), str(UI_DIR / 'sunnypilot' / 'mici')],
                           capture_output=True, text=True, check=True).stdout.split()
    source = ''.join(Path(f).read_text() for f in files if '/tests/' not in f)
    for key in schema.ON_COMMA:
      self.assertRegex(source, rf'["\']{re.escape(key)}["\']', key)

  def test_merged_pages_add_only_what_is_missing(self):
    pages = schema.pages(SCHEMA)
    self.assertEqual(schema.item_keys(pages['toggles'].entries), [])
    self.assertEqual(schema.item_keys(pages['software'].entries), ['DisableUpdates'])
    self.assertNotIn('AdbEnabled', schema.item_keys(pages['developer'].entries))
    self.assertNotIn('CameraOffset', schema.item_keys(pages['models'].entries))

  def test_sub_panels_and_sub_items(self):
    steering = schema.pages(SCHEMA)['steering'].entries
    mads = next(e for e in steering if isinstance(e, schema.SubPanel) and e.spec['trigger_key'] == 'Mads')
    self.assertEqual([i.key for i in mads.items], ['MadsMainCruiseAllowed', 'MadsUnifiedEngagementMode', 'MadsSteeringMode'])
    keys = schema.item_keys(steering)
    self.assertLess(keys.index('BlinkerPauseLateralControl'), keys.index('BlinkerMinLateralControlSpeed'))

  def test_one_word_titles_say_their_section(self):
    cruise = schema.pages(SCHEMA)['cruise'].entries
    vision = next(e for e in cruise if not isinstance(e, schema.SubPanel) and e.key == 'SmartCruiseControlVision')
    self.assertEqual(vision.title, 'Smart Cruise Control: Vision')


class TestValues(OpenpilotTestCase):
  def setUp(self):
    self.params = Params()

  def test_every_setting_is_a_param(self):
    for item in all_items(SCHEMA):
      if item['widget'] != 'info':
        self.assertIsNotNone(schema.param_type(self.params, item['key']), item['key'])

  def test_writes_in_the_param_type(self):
    schema.write_param(self.params, 'Mads', True)
    self.assertIs(self.params.get('Mads'), True)
    schema.write_param(self.params, 'BlinkerPauseLateralControl', True)  # an INT toggle
    self.assertEqual(self.params.get('BlinkerPauseLateralControl'), 1)
    schema.write_param(self.params, 'SpeedLimitMode', 2)
    self.assertEqual(self.params.get('SpeedLimitMode'), 2)
    schema.write_param(self.params, 'TorqueControlTune', 1.0)
    self.assertEqual(self.params.get('TorqueControlTune'), 1.0)
    schema.write_param(self.params, 'TorqueControlTune', '')  # "Default": no value
    self.assertIsNone(self.params.get('TorqueControlTune'))

  def test_options_read_back(self):
    for item in all_items(SCHEMA):
      for option in item.get('options') or []:
        if option['value'] == '':
          continue
        schema.write_param(self.params, item['key'], option['value'])
        picked = schema.selected_option(item['options'], self.params.get(item['key'], return_default=True))
        self.assertEqual(picked, option, item['key'])

  def test_numbers_fit_the_picker(self):
    """A float number is x100 in the picker: its range and step must land on whole numbers there."""
    for item in all_items(SCHEMA):
      if item['widget'] == 'option' and 'step' in item:
        is_float = schema.param_type(self.params, item['key']) == ParamKeyType.FLOAT
        scale = 100 if is_float else 1
        for v in (item['min'], item['max'], item['step']):
          self.assertAlmostEqual(v * scale, round(v * scale), places=6, msg=item['key'])
        self.assertLessEqual((item['max'] - item['min']) / item['step'], 300, item['key'])

  def test_units_and_decimals(self):
    self.assertEqual(schema.unit_label({'metric': 'km/h', 'imperial': 'mph'}, True), 'km/h')
    self.assertEqual(schema.unit_label({'metric': 'km/h', 'imperial': 'mph'}, False), 'mph')
    self.assertEqual(schema.unit_label('second', True), 's')
    self.assertEqual([schema.decimals(s) for s in (1, 0.1, 0.01, 5)], [0, 1, 2, 0])


class TestWidgets(OpenpilotTestCase):
  @classmethod
  def setUpClass(cls):
    super().setUpClass()
    from openpilot.system.ui.lib.application import gui_app
    gui_app.init_window("test_mici_sunnylink_settings")

  def test_every_page_builds_and_writes(self):
    from openpilot.selfdrive.ui.sunnypilot.mici.layouts import schema_panel
    ctx = schema.RuleContext(Params(), capabilities=lambda p: {})
    for page in list(schema.pages(SCHEMA).values()) + list(schema.vehicle_pages(SCHEMA).values()):
      widgets = schema_panel.build(page.entries, ctx)
      self.assertEqual(len(widgets), len(page.entries), page.id)
      for w in widgets:
        if isinstance(w, schema_panel.SchemaToggle):
          w._write(True)
          w.refresh()
          self.assertTrue(w._checked, w.param)
        elif isinstance(w, schema_panel.SchemaChoice):
          option = w.options[-1]
          w.choose(option['value'])
          self.assertEqual(w.value, option['label'].lower(), w.param)

  def test_mici_title(self):
    from openpilot.selfdrive.ui.sunnypilot.mici.layouts.schema_panel import mici_title
    self.assertEqual(mici_title('Enable Modular Assistive Driving System (MADS)'), 'enable modular assistive driving system (MADS)')
    self.assertEqual(mici_title('Enable Custom ACC Speed Intervals'), 'enable custom ACC speed intervals')


if __name__ == '__main__':
  unittest.main()
