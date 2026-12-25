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

    def test_loads_and_terms(self):
        from analytical_addon import member_actions as a

        item = dict(key="LL", pattern="LL", axis="G", value=12.5)
        for invalid in (
            [item, item],
            [dict(item, value=True)],
            [dict(item, value=float("inf"))],
            [dict(item, axis="LX")],
        ):
            with self.assertRaises(ValueError):
                packet(dict(data, members=[dict(bar, loads=invalid)]))
        t = dict(combo="U", caseName="DEAD", factor=1.2)
        for invalid in ([t, t], [dict(t, factor=False)], [dict(t, factor=101)]):
            with self.assertRaises(ValueError):
                a.terms(invalid)
        scene = {}
        a.set_book(scene, "a" * 64, [t], [dict(t, factor=1.4)], data)
        self.assertEqual(a.book(scene, "a" * 64, [dict(t, factor=1.6)], "ETABS")["state"], "conflict")
        self.assertEqual(len(a.book(scene, "b" * 64, [], "Tekla")["peers"]), 1)
        self.assertFalse(a.book(scene, "b" * 64, [dict(t, combo="Otro")], "ETABS")["peers"])
