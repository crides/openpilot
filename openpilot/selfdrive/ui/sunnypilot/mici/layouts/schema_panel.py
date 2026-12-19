"""
The comma 4's controls for sunnylink's settings, built from its schema (settings_schema.py).

A toggle is a BigToggle; a setting with a list of values opens a page of them; a number opens the number
picker; a sunnylink sub-panel is a button to a page of its own. Each control is greyed out or hidden by
the same rules sunnylink uses.
"""
from __future__ import annotations

from openpilot.selfdrive.ui.mici.widgets.button import BigButton, BigToggle
from openpilot.selfdrive.ui.sunnypilot.mici import settings_schema as schema
from openpilot.selfdrive.ui.sunnypilot.mici.widgets.param_option import BigParamOption
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.widgets import Widget
from openpilot.system.ui.widgets.scroller import NavScroller

_CONTEXT: schema.RuleContext | None = None


def context() -> schema.RuleContext:
  """One rule context for every panel: offroad and engaged as the UI sees them."""
  global _CONTEXT
  if _CONTEXT is None:
    _CONTEXT = schema.RuleContext(ui_state.params, offroad=ui_state.is_offroad, engaged=lambda: ui_state.engaged)
  return _CONTEXT


def mici_title(title: str) -> str:
  """The comma 4 writes its titles in lower case; acronyms (MADS, ACC) stay as they are."""
  words = []
  for word in title.split(' '):
    letters = ''.join(c for c in word if c.isalpha())
    words.append(word if len(letters) >= 2 and letters.isupper() else word.lower())
  return ' '.join(words)


class _Gated:
  """Grey out and hide a control by its item's rules."""

  def _gate(self: Widget, ctx: schema.RuleContext, enablement: list, visibility: list):
    if enablement:
      self.set_enabled(lambda: ctx.check(enablement))
    if visibility:
      self.set_visible(lambda: ctx.check(visibility))


class SchemaToggle(BigToggle, _Gated):
  def __init__(self, item: schema.Item, ctx: schema.RuleContext):
    self._item = item
    self._ctx = ctx
    self._title = mici_title(item.title)
    super().__init__(self._title, initial_state=schema.read_bool(ctx.params, item.key), toggle_callback=self._write,
                     description=schema.description(item.spec))
    self._gate(ctx, item.enablement, item.visibility)

  @property
  def param(self) -> str:
    return self._item.key

  def _write(self, checked: bool):
    schema.write_param(self._ctx.params, self._item.key, checked)
    self._ctx.invalidate()

  def refresh(self):
    self.set_checked(schema.read_bool(self._ctx.params, self._item.key))
    suffix = schema.title_suffix(self._item.spec, self._ctx)
    self.set_text(f"{self._title} {suffix.lower()}" if suffix else self._title)

  def show_event(self):
    super().show_event()
    self.refresh()


class SchemaChoice(BigButton, _Gated):
  """A setting with a list of values: shows the current one, and opens a page of them."""

  def __init__(self, item: schema.Item, ctx: schema.RuleContext):
    self._item = item
    self._ctx = ctx
    self._title = mici_title(item.title)
    super().__init__(self._title, "", description=schema.description(item.spec))
    self._gate(ctx, item.enablement, item.visibility)
    self.set_click_callback(self._open)
    self.refresh()

  @property
  def param(self) -> str:
    return self._item.key

  @property
  def options(self) -> list[dict]:
    return self._item.spec.get('options') or []

  def refresh(self):
    self._ctx.invalidate()
    option = schema.selected_option(self.options, self._ctx.param(self._item.key))
    self.set_value(option['label'].lower() if option else str(self._ctx.param(self._item.key)))

  def show_event(self):
    super().show_event()
    self.refresh()

  def choose(self, value):
    schema.write_param(self._ctx.params, self._item.key, value)
    self.refresh()

  def _open(self):
    current = self._ctx.param(self._item.key)
    buttons = []
    for option in self.options:
      btn = BigButton(option['label'].lower(), "selected" if schema.same(current, option['value']) else "")
      btn.set_click_callback(lambda v=option['value']: (self.choose(v), gui_app.pop_widget()))
      if option.get('enablement'):
        btn.set_enabled(lambda rules=option['enablement']: self._ctx.check(rules))
      buttons.append(btn)
    page = NavScroller()
    page._scroller.add_widgets(buttons)
    gui_app.push_widget(page)


class SchemaNumber(BigParamOption, _Gated):
  """A number between min and max: the number picker. A float param is x100 in the picker, as the camera offset."""

  def __init__(self, item: schema.Item, ctx: schema.RuleContext):
    self._item = item
    self._ctx = ctx
    spec = item.spec
    is_float = schema.param_type(ctx.params, item.key) == schema.ParamKeyType.FLOAT
    scale = 100 if is_float else 1
    digits = schema.decimals(spec['step']) if is_float else 0
    unit = spec.get('unit')

    def fmt(raw: int) -> str:
      return f"{raw / scale:.{digits}f}"

    def unit_text() -> str:
      return schema.unit_label(unit, ui_state.is_metric)

    super().__init__(mici_title(item.title), item.key, min_value=round(spec['min'] * scale), max_value=round(spec['max'] * scale),
                     value_change_step=max(1, round(spec['step'] * scale)), float_param=is_float,
                     label_callback=lambda raw: f"{fmt(raw)} {unit_text()}".strip(), picker_label_callback=fmt,
                     picker_unit=unit_text, description=schema.description(spec))
    self._gate(ctx, item.enablement, item.visibility)

  @property
  def param(self) -> str:
    return self._item.key

  def refresh(self):
    super().refresh()
    self._ctx.invalidate()

  def show_event(self):
    super().show_event()
    self.refresh()


class SchemaSubPanelButton(BigButton, _Gated):
  """sunnylink's sub-panel: a button to a page of its settings, there once its trigger holds (MADS on, ...)."""

  def __init__(self, sub: schema.SubPanel, ctx: schema.RuleContext):
    super().__init__(mici_title(sub.label), "")
    self._page = SchemaPageMici(sub.items, ctx)
    self._gate(ctx, sub.enablement + sub.trigger, sub.visibility)
    self.set_click_callback(lambda: gui_app.push_widget(self._page))


def build(entries: list, ctx: schema.RuleContext) -> list[Widget]:
  widgets: list[Widget] = []
  for entry in entries:
    if isinstance(entry, schema.SubPanel):
      widgets.append(SchemaSubPanelButton(entry, ctx))
      continue
    spec = entry.spec
    if entry.widget == 'toggle':
      widgets.append(SchemaToggle(entry, ctx))
    elif spec.get('options'):
      widgets.append(SchemaChoice(entry, ctx))
    elif entry.widget == 'option' and {'min', 'max', 'step'} <= spec.keys():
      widgets.append(SchemaNumber(entry, ctx))
  return widgets


class SchemaPageMici(NavScroller):
  def __init__(self, entries: list, ctx: schema.RuleContext | None = None):
    super().__init__()
    self._scroller.add_widgets(build(entries, ctx or context()))

  def show_event(self):
    context().invalidate()
    super().show_event()


def extend_panel(panel: NavScroller, entries: list, ctx: schema.RuleContext | None = None) -> list[Widget]:
  """Add a sunnylink page's settings to the end of a panel the comma 4 already has."""
  widgets = build(entries, ctx or context())
  panel._scroller.add_widgets(widgets)
  return widgets
