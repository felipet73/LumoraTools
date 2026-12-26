import unittest
import numpy as np
from test_metal_layout import BRACED
from analytical_addon import metal_layout_seismic as seismic


class SeismicPath(unittest.TestCase):
    def test_convex_hull_and_load_reversal(self):
        xy = [(-2, -1), (2, -1), (2, 1), (-2, 1), (0, 0)]
        axial = np.array([[0, 0, 10, 10, 0], [-3, -2, 9, 9, 0], [0, 0, -3, -2, 0], [-1, 1, 1, 1, 5]])
        np.testing.assert_allclose(seismic.minimum_tension(xy, axial), [0, 5, 5, 0])
        np.testing.assert_allclose(seismic.minimum_tension(np.add(xy, [17, -94]), axial), [0, 5, 5, 0])
        self.assertRaises(ValueError, seismic.boundary, [(0, 1), (2, 1), (3, 1)])

    def test_no_sum_of_unrelated_maxima(self):
        v = np.zeros((2, 3, 3))
        v[:, :, 2] = [[-3000, -1000, 9000], [4000, -2000, -3000]]
        o = dict(BRACED, pileTie=True, pileT=4, pileTs=2, pileEfficiency=0.75, blockT=4)
        args = ([(0, 0), (2, 0), (0, 2)], v, ["A", "B"], o)
        self.assertEqual(seismic.lift(*args)["ratio"], 1)
        self.assertEqual(seismic.lift(*args)["blockRatio"], 1.25)
        self.assertEqual(seismic.lift(*args, True)["ratio"], 2)
        self.assertIsNone(seismic.lift(*args, True)["blockRatio"])
        self.assertEqual(seismic.lift(*args)["totalCase"], "B")

    def test_free_edges_do_not_resist(self):
        cap = [0, 0, 2400, 2400, 500]
        p = lambda x, y: seismic.perimeter([x, y], [500, 500], cap, 300)
        self.assertEqual([p(x, y)["bo"] for x, y in [(0, 0), (900, 0), (900, 900)]], [3200, 2200, 1400])
        self.assertNotEqual(p(900, 900)["J"][0, 1], 0)
        load = np.array([[0, 0, 960000, 0, 0, 0]])
        np.testing.assert_allclose(seismic.stress(p(0, 0), load, 300), 1)
        self.assertGreater(seismic.stress(p(900, 900), load, 300).max(), 2)
        # Restore both signed unbalanced moments by integrating shear flow.
        q = p(900, 900)
        forces = np.array([[0, 0, -300000, 1e7, 3e7, 0]])
        v = seismic.stress(q, forces, 300).reshape(-1, 2) * 300
        a, b = (q["lines"] - q["center"]).transpose(1, 0, 2)
        length = np.linalg.norm(b - a, axis=1)
        moment = np.sum((length / 6)[:, None] * ((2 * a + b) * v[:, :1] + (a + 2 * b) * v[:, 1:]), axis=0)
        np.testing.assert_allclose(moment, [-3e7, 1e7])
        self.assertRaises(ValueError, seismic.perimeter, [0, 0], [500, 500], [0, 0, 600, 2400, 500], 300)
