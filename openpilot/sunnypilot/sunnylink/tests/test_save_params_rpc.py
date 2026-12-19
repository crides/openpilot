"""saveParams as sunnylink calls it, through the athena dispatcher (with its validators)."""
import json
import uuid

import pytest

from openpilot.common.params import Params
from openpilot.system.athena.rpc import handle

# sunnylink's map download: every value base64 but the title, which comes as plain text
MAP_DOWNLOAD = {"OsmLocationName": "VVM=", "OsmLocationTitle": "United States", "OsmLocal": "MQ==", "OsmDbUpdatesCheck": "MQ==",
                "OsmStateName": "Q0E=", "OsmStateTitle": "Q2FsaWZvcm5pYQ=="}


@pytest.fixture
def sunnylinkd(monkeypatch):
  from openpilot.common.prefix import OpenpilotPrefix
  with OpenpilotPrefix(f'save_params_rpc_{uuid.uuid4().hex[:8]}'):  # its own params under xdist
    import openpilot.sunnypilot.sunnylink.athena.sunnylinkd as sl
    from openpilot.sunnypilot.sunnylink.utils import save_param_from_base64_encoded_string
    monkeypatch.setattr(sl, 'params', Params())
    # athena/tests/test_sunnylinkd.py swaps this for a mock and can leave it behind on the worker
    monkeypatch.setattr(sl, 'save_param_from_base64_encoded_string', save_param_from_base64_encoded_string)
    yield sl


def call(sl, values: dict, compression: bool = False) -> dict:
  return json.loads(handle(json.dumps({"jsonrpc": "2.0", "method": "saveParams", "params": [values, compression], "id": "1"}), sl.dispatcher))


def test_the_map_download_is_saved(sunnylinkd):
  assert "error" not in call(sunnylinkd, MAP_DOWNLOAD)
  p = Params()
  assert p.get("OsmLocationName") == "US"
  assert p.get("OsmStateName") == "CA"
  assert p.get("OsmStateTitle") == "California"
  assert p.get("OsmLocationTitle") == "United States"
  assert p.get_bool("OsmLocal") and p.get_bool("OsmDbUpdatesCheck")


def test_an_unencoded_non_string_value_is_refused_alone(sunnylinkd):
  assert "error" not in call(sunnylinkd, {"OsmLocal": "yes", "OsmLocationName": "VVM="})
  p = Params()
  assert p.get("OsmLocal") is None
  assert p.get("OsmLocationName") == "US"


def test_unknown_keys_and_non_strings_are_still_invalid(sunnylinkd):
  assert "error" in call(sunnylinkd, {"OsmLocationName": 1})
  assert "error" in call(sunnylinkd, {"../../etc/passwd": "MQ=="})
