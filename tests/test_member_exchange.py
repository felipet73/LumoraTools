import json
import unittest
import test_frame  # noqa: F401
from analytical_addon.member_exchange import packet, subset

bar = dict(
    id="guid",
    name="1",
    profile="I",
    start=[0, 0, 0],
    end=[0, 0, 5000],
    section=[580, 320, 20, 26],
    normal=[0, 1, 0],
)
data = dict(schema="lumora.members/1", source="ETABS", model="Example", units="mm", members=[bar])


class Exchange(unittest.TestCase):
    def test_selection(self):
        for source in ("Tekla", "ETABS"):
            data1 = dict(data, source=source)
            data2 = dict(data1, members=[dict(bar, id="2", normal=None, section=None)])
            result = subset([json.dumps(data1), json.dumps(data2)])
            self.assertEqual([m["id"] for m in result["members"]], ["guid", "2"])
            self.assertIsNone(result["members"][1]["section"])

    def test_invalid_dimensions_and_units(self):
        for row in (
            dict(bar, start=bar["end"]),
            dict(bar, normal=[0, 0, 1]),
            dict(bar, end=[0, 0, float("nan")]),
            dict(bar, section=[300, 100, 5, 160]),
        ):
            with self.assertRaises(ValueError):
                packet(dict(data, members=[row]))
        for updates in (dict(units="m"), dict(members=[]), dict(schema="other")):
            with self.assertRaises(ValueError):
                packet(dict(data, **updates))

    def test_different_models_and_duplicates(self):
        for updates in (dict(model="B"), dict(source="Tekla"), {}):
            with self.assertRaises(ValueError):
                subset([json.dumps(data), json.dumps(dict(data, **updates))])
