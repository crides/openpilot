"""
Copyright (c) 2026-, Zeph Leggett.

Ported from zoompilot's mici widgets (MIT License).

A BigButton that shows a numeric param and opens the number picker on tap.
"""
from collections.abc import Callable

from openpilot.selfdrive.ui.mici.widgets.button import BigButton
from openpilot.selfdrive.ui.sunnypilot.mici.widgets.number_picker import NumberPickerScreen, read_scaled_param
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.sunnypilot.lib.switch import SWITCH_VALUE, Switch
from openpilot.system.ui.widgets.scroller import NavScroller


class BigParamOption(BigButton):
  """A BigButton that shows a numeric param value; opens a picker screen on tap. A float param is x100 in the picker."""

  def __init__(self, text: str, param: str, min_value: int, max_value: int,
               value_change_step: int | Callable[[], int] = 1, label_callback: Callable | None = None,
               value_map: dict[int, int] | None = None, float_param: bool = False,
               picker_label_callback: Callable | None = None,
               picker_unit: str | Callable[[], str] = "", picker_item_width: int = 0, switch: Switch | None = None, **kwargs):
    super().__init__(text, "", **kwargs)
    self._param = param
    self._min_value = min_value
    self._max_value = max_value
    self._step = value_change_step
    self._label_callback = label_callback
    self._value_map = value_map
    self._float_param = float_param
    self._picker_label_callback = picker_label_callback
    self._picker_unit = picker_unit
    self._picker_item_width = picker_item_width
    self._switch = switch  # a bool param as the picker's first item
    self._current = self._read_value()
    self._update_display()
    self.set_click_callback(self._open_picker)

  def _read_value(self) -> int:
    return read_scaled_param(ui_state.params, self._param, self._float_param, self._min_value, self._switch)

  @property
  def switched(self) -> bool:
    return self._switch is not None and self._current == SWITCH_VALUE

  def _update_display(self):
    if self.switched:
      self.set_value(self._switch.label)
      return
    display_val = self._value_map[self._current] if self._value_map and self._current in self._value_map else self._current
    self.set_value(self._label_callback(display_val) if self._label_callback else str(display_val))

  def refresh(self):
    new = self._read_value()
    if new != self._current:
      self._current = new
    self._update_display()

  def create_picker_screen(self):
    kwargs = {'item_width': self._picker_item_width} if self._picker_item_width else {}
    return NumberPickerScreen(
      title=self.text.replace("\n", " "), param=self._param, min_value=self._min_value, max_value=self._max_value,
      step=self._step() if callable(self._step) else self._step, label_callback=self._picker_label_callback, value_map=self._value_map,
      float_param=self._float_param, unit=self._picker_unit, switch=self._switch, **kwargs,
    )

  def _open_picker(self):
    view = NavScroller()
    view._scroller._show_scroll_indicator = False
    view._scroller._pad = 0
    view.set_back_callback(lambda: self.refresh())
    view._scroller.add_widgets([self.create_picker_screen()])
    view._scroller.set_scrolling_enabled(False)
    gui_app.push_widget(view)
