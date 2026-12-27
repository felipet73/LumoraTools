"""Hydraulics checks with independent analytical cases, without Blender."""

from importlib import import_module
from pathlib import Path
from types import ModuleType
import math
import sys
import unittest

package = ModuleType("water_addon")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "blender" / "lumora_blender")]
sys.modules[package.__name__] = package
hydro = import_module("water_addon.cad_hydraulics")


def run(a, b, **options):
    water = dict(mode="PRESSURE", bore=50, minimumBar=1, roughness=0.0015, maxSpeed=3)
    water.update(options)
    return dict(category="IfcPipeSegment", points=[a, b], widthMm=60, kind="path", water=water)


balance = import_module("water_addon.cad_balance")
outlet = import_module("water_addon.cad_outlet")


class ReliefOutletTest(unittest.TestCase):
    def plan(self, *boxes, **kwargs):
        c = dict(target=[100,2,.4],approved=True,maxBar=.6,maxSpeed=3,flowLps=.8,
                 clearanceMm=50,roughnessMm=.045,elbowK=.9,gapMm=150)
        c.update(kwargs)
        return outlet.solve(c,[100,0,.592],dict(dn=15,peakLps=.734),boxes)

    def test_free_outlet(self):
        result = self.plan()
        self.assertEqual((result["status"],result["dn"],result["elbows"]),("SIZED",20,2))
        self.assertAlmostEqual(result["speed"],.0008/(math.pi*.02093**2/4))
        self.assertAlmostEqual(result["backBar"],.23978878224)
        self.assertAlmostEqual(result["requiredBar"]-result["backBar"],.45*998.2*9.80665/1e5)
        self.assertEqual(self.plan(maxSpeed=2)["dn"],25)
        self.assertEqual(self.plan(maxBar=.2)["dn"],25)
        self.assertEqual(self.plan(maxBar=.01)["status"],"LIMIT")
        self.assertEqual(self.plan(target=[100,2,10])["status"],"LIMIT")
        self.assertEqual(self.plan(approved=False)["status"],"UNCONFIRMED")
        self.assertEqual(self.plan(maxBar=float("nan"))["status"],"MISSING")
        self.assertEqual(self.plan(flowLps=.3)["flowLps"],.734)

    def test_alternate_and_air_gap(self):
        wall = ("column",([99.9,.8,0],[100.1,1.2,5]))
        result = self.plan(wall)
        self.assertEqual(result["elbows"],4)
        self.assertAlmostEqual(result["length"],4.292)
        self.assertEqual(result["points"][-1],[100,2,.4])
        floor = ("floor",([99,1,.2],[101,3,.22]))
        self.assertEqual(self.plan(floor),dict(status="BLOCKED",blocker="floor"))
        self.assertEqual(self.plan(target=[100,0,0])["status"],"GEOMETRY")
        self.assertEqual(self.plan(wall,maxBar=.1)["status"],"LIMIT")


def _edge(a, b, rise=0):
    return dict(a=a, b=b, bore=50, roughness=.0015, lengths=[10], rises=[rise],
                coefficients=[0], rate=12, manning=.013, fill=75)


def _node(kind, value=0, z=0):
    return dict(kind=kind, value=value, z=z)


class SharedSurgeTest(unittest.TestCase):
    def scenario(self):
        return dict(mode="PRESSURE", nodes=[_node("SOURCE",3), _node("FLOW",1)],
                    pipes=[dict(_edge(0,1), lengths=[100])],
                    surge=dict(wave=1000,duration=.35,limit=6,atmosphere=101.325,vapor=2.339))

    def test_cloud_trial_uses_only_protected_results_at_reviewed_site(self):
        import json
        trial = import_module("water_addon.cad_water_trial")
        data = self.scenario()
        data["nodes"][1].update(value=.68, motion=dict(delay=.02, ramp=.015))
        catalog = json.loads((Path(__file__).parents[1]/"docs/catalogo-ondas-alivio-ejemplo.json").read_text(encoding="utf8"))
        catalog[0].update(minBar=4.211187026158511, maxBar=4.211187026158511)
        line = dict(dn=40, boreMm=40.89, length=3.122, elbows=2, staticBar=0, maxBar=3,
                    roughnessMm=.045, elbowK=.9, designLps=.8, summitBar=.044050491135)
        data["surge"].update(separation=True, protect=True, duration=.38, catalog=catalog,
                             convergencePct=2, maxRefinements=7, lines={"0:RELIEF:40:0:0":line},
                             propagation=dict(speed=250, stepMs=1, filling=dict(initialPct=99,airL=.015,exponent=1.2)))
        readings = [dict(metric=k, measured=v, tolerance=.001) for k,v in
                    zip(["high","low","peakBar","peakLps"], [4.8065,2.3992,.6112,.4089])]
        batch = dict(format="lumora-water-trial/1", projectId="88888888-8888-4888-8888-888888888888",
                     fingerprint="a"*64, network=data, sites=[dict(pipe=0, station=1)], readings=readings)
        result = trial.check(dict(batch=batch))
        self.assertEqual(result["status"], "MATCH", result)
        series = dict(batch, format="lumora-water-trial/2", readings=[])
        history = trial.check(dict(batch=series))
        self.assertEqual(history["status"], "TRACE")
        trace = history["trace"]
        samples = trace["samples"]
        self.assertEqual(len(samples), 6081)
        self.assertAlmostEqual(trace["step"]*(len(samples)-1), .38)
        self.assertAlmostEqual(samples[0][0], 2.96782859777, places=2)
        self.assertEqual(samples[0][1], 0)
        self.assertAlmostEqual(max(q for p,q,b in samples), result["values"][3])
        self.assertAlmostEqual(max(b for p,q,b in samples), result["values"][2])
        self.assertLess(min(b for p,q,b in samples), 0)
        self.assertTrue(all(len(sample) == 3 for sample in samples))
        self.assertNotIn("trace", result)
        fit = dict(wave=1000, speed=250)
        original = dict(data["surge"], wave=980, propagation=dict(data["surge"]["propagation"], speed=245))
        proposed = dict(series, format="lumora-water-trial/3", fit=fit, network=dict(data, surge=original))
        calibrated = trial.check(dict(batch=proposed))
        self.assertEqual(calibrated["fit"], fit)
        self.assertEqual(calibrated["trace"], trace)
        parameters = dict(roughnessFactor=1, lossFactor=1, outletRoughnessMm=.045, elbowK=.9,
                          airDeltaL=0, openingMs=20, closingMs=45)
        extended = dict(proposed, format="lumora-water-trial/4", adjustment=parameters)
        replayed = trial.check(dict(batch=extended))
        self.assertEqual(replayed["trace"], trace)
        self.assertEqual(replayed["adjustment"], parameters)
        drivers = replayed["excitation"]
        self.assertEqual(drivers, calibrated["excitation"])
        self.assertEqual((drivers["roughPipes"], drivers["lossTerms"]), (1, 0))
        self.assertGreater(drivers["cycles"], 0)
        self.assertTrue(0 <= drivers["firstOpen"] <= .38)
        self.assertNotIn("excitation", history)
        timing = drivers["timing"]
        self.assertAlmostEqual(timing["pipeTravelMs"], 100)
        self.assertAlmostEqual(timing["outletTravelMs"], 12.488)
        self.assertEqual(timing["fastestRampMs"], 15)
        self.assertFalse(timing["stepChange"])
        self.assertEqual((timing["openingMs"], timing["closingMs"]), (20, 45))
        # A step on a control and a slower node ramp must both be reported.
        control = dict(motion=dict(delay=.02))
        both = dict(data, pipes=[dict(data["pipes"][0], deviceB=control)])
        mix = trial._timing(both, batch["sites"][0], dict(travelMs=12.488))
        self.assertTrue(mix["stepChange"])
        self.assertEqual(mix["fastestRampMs"], 15)
        # A zero multiplier must not masquerade as a missing source coefficient.
        source = dict(proposed["network"], pipes=[dict(data["pipes"][0], coefficients=[2])])
        zero = dict(extended, network=source, adjustment=dict(parameters, lossFactor=0))
        replay_zero = trial.check(dict(batch=zero))
        self.assertEqual(replay_zero["trace"], trace)
        self.assertEqual(replay_zero["excitation"]["lossTerms"], 1)
        updated = dict(parameters, roughnessFactor=2, lossFactor=3, outletRoughnessMm=.11,
                       elbowK=1.5, airDeltaL=.01, openingMs=17, closingMs=49)
        pipe = dict(data["pipes"][0], coefficients=[2])
        model = trial._adjust(dict(data, pipes=[pipe]), updated)
        self.assertEqual(model["pipes"][0]["roughness"], pipe["roughness"]*2)
        self.assertEqual(model["pipes"][0]["coefficients"], [6])
        self.assertEqual(pipe["coefficients"], [2])
        modified = model["surge"]
        self.assertAlmostEqual(modified["propagation"]["filling"]["airL"], .025)
        self.assertEqual(modified["catalog"][0]["travel"]["openingMs"], 17)
        self.assertEqual(modified["catalog"][0]["travel"]["closingMs"], 49)
        self.assertEqual(catalog[0]["travel"]["openingMs"], 20)
        self.assertEqual(data["surge"]["propagation"]["filling"]["airL"], .015)
        outlet = next(iter(modified["lines"].values()))
        self.assertEqual((outlet["roughnessMm"], outlet["elbowK"]), (.11, 1.5))
        self.assertEqual((line["roughnessMm"], line["elbowK"]), (.045, .9))
        invalid = trial.check(dict(batch=dict(extended, adjustment=dict(parameters, airDeltaL=-1))))
        self.assertEqual((invalid["status"], invalid["reason"]), ("PENDING", "PARAMETER"))
        for bad in (None, {}, dict(parameters, openingMs=0), dict(parameters, elbowK=21),
                    dict(parameters, lossFactor=float("nan"))):
            with self.assertRaises(trial.LinkError):
                trial.check(dict(batch=dict(extended, adjustment=bad)))
        with self.assertRaises(trial.LinkError):
            trial.check(dict(batch=dict(proposed, adjustment=parameters)))
        self.assertEqual((original["wave"], original["propagation"]["speed"]), (980, 245))
        for bad in (None, {}, dict(fit, speed=3001), dict(fit, wave=float("nan")), dict(fit, speed=True)):
            with self.assertRaises(trial.LinkError):
                trial.check(dict(batch=dict(proposed, fit=bad)))
        with self.assertRaises(trial.LinkError):
            trial.check(dict(batch=dict(series, fit=fit)))
        with self.assertRaises(trial.LinkError):
            trial.check(dict(batch=dict(series, readings=readings)))
        readings[0]["measured"] = 5
        changed = trial.replay(batch)
        self.assertEqual(changed["status"], "DEVIATION")
        self.assertEqual(changed["values"], result["values"])
        batch["sites"][0]["station"] = 0
        self.assertEqual(trial.replay(batch)["reason"], "SITE")
        batch["sites"][0]["station"] = 1
        data["surge"]["maxRefinements"] = 2
        self.assertEqual(trial.replay(batch)["status"], "PENDING")
        self.assertNotIn("trace", trial.replay(series))
        readings[0]["tolerance"] = float("nan")
        with self.assertRaises(trial.LinkError):
            trial.check(dict(batch=batch))

    def test_valve_curve_and_discharge_are_solved_together(self):
        import json
        relief = import_module("water_addon.cad_relief")
        products = json.loads((Path(__file__).parents[1]/"docs/catalogo-curvas-agua-ejemplo.json").read_text(encoding="utf8"))
        data = self.scenario()
        data["nodes"][1]["motion"] = dict(delay=.02, ramp=0)
        s = data["surge"]
        s.update(separation=True, protect=True, combine=True, pairsOnly=True, duration=.8,catalog=products)
        bundle = dict(batch=dict(network=data,format="lumora-water/6"))
        def solve():
            return balance.check(bundle)["surge"]["protection"]
        free = solve()
        self.assertEqual(free["devices"][0]["product"],0)
        line = dict(dn=40,boreMm=40.89,length=3.1,elbows=2,staticBar=0.,maxBar=.6,
                    roughnessMm=.045,elbowK=.9,designLps=1)
        s["lines"] = {relief.key(free["devices"]):line}
        d = solve()
        self.assertAlmostEqual(d["feedback"]["freeHigh"],free["high"])
        self.assertAlmostEqual(d["feedback"]["peakBar"],.0061631437)
        self.assertAlmostEqual(d["high"],4.68300721)
        self.assertAlmostEqual(d["peakLps"],.65651224)
        self.assertLess(d["peakLps"],free["peakLps"])
        line["length"] = 40
        self.assertGreater(solve()["high"],d["high"])
        line["maxBar"] = .001
        self.assertEqual(solve()["kind"],"TANK")

    def test_outlet_characteristic_arrival_and_open_end_reflection(self):
        wave = import_module("water_addon.cad_relief_wave")
        line = dict(dn=40,boreMm=40,length=2.,elbows=2,staticBar=0.,maxBar=1.,
                    roughnessMm=.045,elbowK=.9,designLps=1)
        pipe = wave.OutletReach(line,40,dict(speed=500),.001)
        self.assertEqual(pipe.n,4)
        self.assertAlmostEqual(pipe.pressure(.1),.3971715,places=4)
        pipe.commit(.1)
        for tick in range(1,9):
            pipe.incoming()
            if tick<4:
                self.assertEqual(pipe.outflow,0)
            if tick==4:
                self.assertAlmostEqual(pipe.outflow,.2,places=3)
            if tick<8:
                self.assertLess(abs(pipe.incident),.001)
            pipe.commit(0)
        self.assertAlmostEqual(pipe.incident,-.7943,places=3)

    def test_stroke_respects_full_travel_and_reseating(self):
        wave = import_module("water_addon.cad_relief_wave")
        spec = dict(kind="RELIEF",curve=dict(points=[[0,0],[1,2]]),setting=4,
                    travel=dict(openingMs=4,closingMs=8,reseatPct=90,source="test bench"))
        valve = wave.Stroke(spec,.001)
        for _ in range(10):
            self.assertEqual(valve.flow(5),.5)
        self.assertEqual(valve.flow(3.9,True),0)
        for step in range(1,5):
            self.assertEqual(valve.flow(5,True),step*.5)
        self.assertGreater(valve.flow(3.9,True),0)
        self.assertEqual(valve.position,.875)
        for _ in range(7):
            valve.flow(3.5,True)
        self.assertEqual(valve.position,0)
        self.assertEqual(valve.cycles,1)
        self.assertAlmostEqual(valve.closed-valve.opened,.011)
        for k,v in (("openingMs",0),("closingMs",-1),("reseatPct",100),("source","")):
            with self.assertRaises(ValueError):
                wave.check_travel(dict(spec,travel=dict(spec["travel"],**{k:v})))

    def test_flooded_discharge_and_timed_valve(self):
        import json
        products=json.loads((Path(__file__).parents[1]/"docs/catalogo-ondas-alivio-ejemplo.json").read_text(encoding="utf8"))
        data=self.scenario()
        data["nodes"][1].update(value=.68,motion=dict(delay=.02,ramp=.015))
        line=dict(dn=40,boreMm=40.89,length=3.122,elbows=2,staticBar=0.,maxBar=1.,
                  roughnessMm=.045,elbowK=.9,designLps=.8,summitBar=.0441)
        s=data["surge"]
        s.update(separation=True,protect=True,duration=.8,catalog=products,
                 lines={"0:RELIEF:40:0:0":line},propagation=dict(speed=250,stepMs=1))
        def solve():
            return balance.check(dict(batch=dict(network=data,format="lumora-water/7")))["surge"]["protection"]
        d=solve()
        self.assertEqual(d["status"],"SIZED")
        self.assertAlmostEqual(d["high"],5.09445562,places=5)
        r=d["feedback"]["response"]
        self.assertEqual(r["cells"],12)
        self.assertEqual(r["cycles"],3)
        self.assertAlmostEqual(r["travelMs"],12.488)
        self.assertGreater(r["outletPeakLps"],d["peakLps"])
        line["maxBar"]=.6
        self.assertEqual(solve()["warning"],"LINE")
        line["maxBar"]=1
        s["propagation"]["speed"]=300
        self.assertEqual(solve()["warning"],"WAVE")
        s["propagation"]["speed"]=2500
        self.assertEqual(solve()["warning"],"GRID")

    def test_blind_pocket_and_vented_front_mass_balance(self):
        model = import_module("water_addon.cad_outlet_filling")
        line=dict(dn=40,boreMm=40.89,length=3.122,elbows=2,staticBar=0.,maxBar=3.,
                  roughnessMm=.045,elbowK=.9,designLps=.8,summitBar=0.)
        conf=dict(speed=250,stepMs=1,filling=dict(initialPct=50,airL=.015,exponent=1.2))
        reach=model.FillingReach(line,40,conf,.001,1.,-.98)
        reach.incoming()
        pressure=reach.pressure(.8)
        reach.pressure(.2)
        self.assertEqual(reach.air,.015)
        reach.commit(.8)
        self.assertAlmostEqual(reach.air,.015/(1+pressure)**(1/1.2),places=10)
        self.assertAlmostEqual(reach.wet-reach.capacity*.5+.015-reach.air,.0008,places=10)
        self.assertEqual(reach.water,0)
        self.assertIsNone(reach.full)
        reach.mouth(-.5)
        reach.mouth(.7)
        self.assertAlmostEqual(reach.water,.0002)

    def test_discharge_grid_convergence_and_collapse(self):
        import json
        data=self.scenario()
        data["nodes"][1].update(value=.68,motion=dict(delay=.02,ramp=.015))
        line=dict(dn=40,boreMm=40.89,length=3.122,elbows=2,staticBar=0.,maxBar=3.,
                  roughnessMm=.045,elbowK=.9,designLps=.8,summitBar=.0441)
        products=json.loads((Path(__file__).parents[1]/"docs/catalogo-ondas-alivio-ejemplo.json").read_text(encoding="utf8"))
        s=data["surge"]
        fill=dict(initialPct=0,airL=0,exponent=1.2)
        s.update(separation=True,protect=True,duration=.38,catalog=products,convergencePct=2.,
                 lines={"0:RELIEF:40:0:0":line},propagation=dict(speed=250,stepMs=1,filling=fill))
        def solve(fmt="lumora-water/8"):
            result=balance.check(dict(batch=dict(network=data,format=fmt)))["surge"]
            feedback=result["protection"]["feedback"]
            grid=result["convergence"]
            self.assertEqual(grid,feedback["convergence"])
            self.assertEqual(len(grid["samples"]),3)
            self.assertAlmostEqual(grid["samples"][0]["stepMs"],4*grid["samples"][2]["stepMs"])
            return grid,feedback["response"]["filling"]
        grid,f=solve()
        self.assertEqual(grid["status"],"PASS")
        self.assertIsNone(f["fullAt"])
        self.assertGreater(f["finalPct"],1)
        self.assertEqual(f["deliveredL"],0)
        fill.update(initialPct=99,airL=.015)
        grid,f=solve()
        self.assertEqual(grid["status"],"REFINE")
        self.assertLess(f["airMinL"],.015)
        self.assertGreater(f["deliveredL"],0)
        self.assertGreater(f["fullAt"],0)
        fill.update(initialPct=100,airL=0)
        s["propagation"]["speed"]=340
        grid,f=solve()
        self.assertGreater(f["collapses"],0)
        self.assertGreater(f["peakVoidL"],f["endVoidL"])
        self.assertTrue(grid["eventsChanged"])
        self.assertEqual(grid["status"],"REFINE")
        link=import_module("water_addon.link")
        with self.assertRaises(link.LinkError):
            solve("lumora-water/7")
        # v8 remains reproducible. v9 promotes the last safe grid and
        # measures vapor episodes independently from mesh node counts.
        def refine():
            result=balance.check(dict(batch=dict(network=data,format="lumora-water/9")))["surge"]
            design=result["protection"]
            audit=result["convergence"]
            self.assertEqual(design["feedback"]["convergence"],audit)
            self.assertEqual(design["offers"][0]["high"],design["high"])
            return audit,design
        # Use the exact 0.45 m outlet rise from the shared Revit fixture.
        line["summitBar"]=.45*hydro.RHO*hydro.G/1e5
        s["maxRefinements"]=7
        grid,d=refine()
        self.assertEqual(grid["status"],"PASS")
        self.assertLessEqual(grid["errorPct"],2.)
        self.assertGreater(grid["samples"][1]["deltaPct"],2.)
        self.assertEqual([m["episodes"] for m in grid["samples"][-3:]],[3,3,3])
        self.assertEqual(grid["samples"][-1]["scale"],32)
        self.assertEqual(d["feedback"]["response"]["cells"],288)
        self.assertAlmostEqual(d["high"],grid["samples"][-1]["high"])
        self.assertAlmostEqual(d["feedback"]["peakBar"],1.630972,places=5)
        d["feedback"]["peakBar"]=-5
        self.assertGreater(refine()[1]["feedback"]["peakBar"],1.)
        fill.update(initialPct=99,airL=.015)
        s["propagation"]["speed"]=250
        s["maxRefinements"]=2
        grid,d=refine()
        self.assertEqual(grid["status"],"REFINE")
        self.assertEqual(d["feedback"]["response"]["cells"],12)
        line["maxBar"]=.59
        self.assertEqual(refine()[0]["status"],"UNSAFE")
        line["maxBar"]=3
        s["maxRefinements"]=7
        grid,d=refine()
        self.assertEqual(grid["status"],"PASS")
        self.assertEqual(d["feedback"]["response"]["cells"],192)
        self.assertAlmostEqual(d["feedback"]["peakBar"],.611217,places=5)
        self.assertEqual(d["devices"][0]["peakLps"],d["peakLps"])
        self.assertEqual(d["peakLps"],grid["samples"][-1]["peakLps"])
        s["maxRefinements"]=10
        with self.assertRaises(link.LinkError):
            refine()
        del s["maxRefinements"]
        fill["airL"]=-1
        with self.assertRaises(link.LinkError):
            solve()

    def test_incomplete_grid_verification_is_not_a_pass(self):
        audit=import_module("water_addon.cad_convergence")
        trial=dict(steps=1500,step=.001,rows=[dict(high=1.,low=0.,collapses=0,vaporPeakL=0)])
        g=audit.verify(dict(convergencePct=2.),None,(),trial,[],[400])
        self.assertEqual(g["status"],"LIMIT")
        self.assertEqual(len(g["samples"]),1)

    def test_curve_domain_and_implicit_boundary(self):
        relief = import_module("water_addon.cad_relief")
        protection = import_module("water_addon.cad_balance_protection")
        curve = dict(points=[[0,0],[.5,1],[1,3]],backFactor=.8,sheet="test")
        self.assertEqual(relief.rate(curve["points"],.75),2.)
        line = dict(dn=20,boreMm=20.93,length=2,elbows=2,staticBar=.1,maxBar=2,
                    roughnessMm=.045,elbowK=.9,designLps=3)
        spec = dict(kind="RELIEF",dn=15,liters=0,setting=4,curve=curve,line=line)
        tap = protection.Tap(spec,3,101,.01)
        target = 4.5+.8*relief.back(line,15,1)
        h,_ = tap.solve(target*hydro.BAR+1,1000,-1,lambda x:0.)
        self.assertAlmostEqual(h/hydro.BAR,target)
        self.assertAlmostEqual(tap.peak,1.)
        self.assertAlmostEqual(tap.drain,.01)
        self.assertIsNone(tap.issue)
        tap.solve(10*hydro.BAR,1000,-1,lambda x:0.)
        self.assertEqual(tap.issue,"CURVE")
        for pts in ([[0,0],[1,1],[1,2]], [[0,0],[1,1],[2,.8]], [[0,0],[1,float("nan")]]):
            with self.assertRaises(ValueError):
                relief.check_curve(dict(curve=dict(curve,points=pts),kind="RELIEF",maxLps=3))

    def test_combined_devices_share_one_transient(self):
        data = self.scenario()
        data["nodes"][1]["motion"] = dict(delay=.02, ramp=0)
        data["surge"].update(separation=True, protect=True, combine=True, duration=.8)
        result = balance.calculate(data)["surge"]
        proposal = result["protection"]
        self.assertEqual(proposal["status"], "SIZED")
        a, b = proposal["devices"]
        self.assertEqual((a["kind"], b["kind"]), ("RELIEF", "TANK"))
        self.assertNotEqual(a["station"], b["station"])
        self.assertGreater(min(a["peakLps"], b["peakLps"]), 0)
        self.assertGreater(result["rows"][0]["high"], 13)
        self.assertAlmostEqual(proposal["high"], 4.287177, places=5)
        self.assertGreater(proposal["low"], 2.93)

    def test_installed_price_and_catalog_filters(self):
        import json
        catalog = json.loads((Path(__file__).parents[1]/"docs/catalogo-protecciones-ejemplo.json").read_text(encoding="utf8"))
        data = self.scenario()
        data["nodes"][1]["motion"] = dict(delay=.02, ramp=0)
        data["surge"].update(separation=True, protect=True, combine=True, duration=.8, catalog=catalog)
        catalog.extend([dict(catalog[1], sku="C", pn=5, priceCents=1),
                        dict(catalog[1], sku="D", maxLps=.01, priceCents=1)])
        best = balance.calculate(data)["surge"]["protection"]
        self.assertEqual(best["costCents"],6000)
        self.assertEqual(best["devices"][0]["product"],1)
        data["surge"]["pairsOnly"] = True
        pair = balance.calculate(data)["surge"]["protection"]
        self.assertEqual(pair["costCents"],19000)
        self.assertEqual([v["costCents"] for v in pair["offers"]],[19000,26000])
        catalog.append(catalog[0])
        with self.assertRaises(ValueError):
            balance.calculate(data)
        catalog.pop()
        catalog[0]["priceCents"] = -1
        with self.assertRaises(ValueError):
            balance.calculate(data)

    def test_fast_closure_matches_joukowsky_and_warns_on_vapor(self):
        data=self.scenario()
        data["nodes"][1]["motion"]=dict(delay=.02,ramp=0)
        result=balance.calculate(data)
        wave=result["surge"]
        expected=998.2*1000*result["pipes"][0]["velocity"]/1e5
        self.assertLess(abs(wave["rows"][0]["rise"]-expected),expected*.03)
        self.assertTrue(wave["exceeds"])
        self.assertTrue(wave["cavitation"])
        data["nodes"][1]["motion"]["ramp"]=.32
        slow=balance.calculate(data)["surge"]
        self.assertLess(slow["rows"][0]["high"],wave["rows"][0]["high"])

    def test_pump_and_linear_kv(self):
        data=self.scenario()
        p=data["pipes"][0]
        p.update(deviceA=dict(kind="PUMP",shut=40,head=30,rated=1,motion=dict(delay=.02,ramp=.04)),
                 deviceB=dict(kind="VALVE",kv=36,opening=50))
        result=balance.calculate(data)
        self.assertEqual(result["pipes"][0]["gain"],30)
        self.assertAlmostEqual(result["pipes"][0]["valveLoss"],.04*hydro.BAR)
        self.assertLess(result["surge"]["rows"][0]["low"],result["minBar"])
        p["deviceA"]["reverse"]=True
        with self.assertRaisesRegex(ValueError,"pumpRange"):
            balance.calculate(data)

    def test_held_setting_preserves_steady_state(self):
        data=self.scenario()
        data["pipes"][0].update(deviceB=dict(kind="VALVE",kv=20,opening=100,motion=dict(delay=.01,ramp=0,target=100)),
                                coefficients=[1.4])
        result=balance.calculate(data)
        self.assertLess(result["surge"]["rows"][0]["rise"],1e-7)

    def test_bad_inputs_are_not_safe_results(self):
        data=self.scenario()
        with self.assertRaisesRegex(ValueError,"event"):
            balance.calculate(data)
        data["nodes"][1]["motion"]=dict(delay=.1)
        data["surge"]["wave"]=0
        with self.assertRaisesRegex(ValueError,"input"):
            balance.calculate(data)
        data["surge"]["wave"]=1000
        data["pipes"][0]["lengths"]=[.0001]
        with self.assertRaisesRegex(ValueError,"resolution"):
            balance.calculate(data)
        data["mode"]="GRAVITY"
        with self.assertRaisesRegex(ValueError,"pressureOnly"):
            balance.calculate(data)


    def test_column_separation_collapse_and_resimulated_relief(self):
        data = self.scenario()
        data["surge"].update(separation=True, protect=True, duration=.8)
        data["nodes"][1]["motion"] = dict(delay=.02)
        wave = balance.calculate(data)["surge"]
        row, design = wave["rows"][0], wave["protection"]
        self.assertAlmostEqual(row["low"], wave["vaporBar"])
        self.assertGreater(row["vaporPeakL"], row["vaporEndL"])
        self.assertGreater(row["collapses"], 0)
        self.assertGreater(row["highAt"], .4)
        self.assertEqual((design["status"], design["kind"]), ("SIZED", "RELIEF"))
        self.assertGreater(design["dischargeL"], 0)
        self.assertLessEqual(design["high"], 6)
        self.assertGreaterEqual(design["low"], 0)
        self.assertEqual(balance.calculate(data)["surge"], wave)
        self.assertFalse(wave["shortWindow"])
        data["surge"]["duration"] = .15
        self.assertTrue(balance.calculate(data)["surge"]["shortWindow"])

    def test_rotor_trip_tank_and_unachievable_minimum(self):
        data = self.scenario()
        data["surge"].update(separation=True, protect=True, duration=.6, minimum=2.5, limit=10)
        rotor = dict(inertia=.001, rpm=1500, efficiency=80)
        pump = dict(kind="PUMP", shut=40, head=30, rated=1, motion=dict(delay=.02), rotor=rotor)
        data["pipes"][0]["deviceA"] = pump
        wave = balance.calculate(data)["surge"]
        self.assertEqual(wave["protection"]["kind"], "TANK")
        self.assertEqual(wave["protection"]["status"], "SIZED")
        self.assertGreater(wave["protection"]["liters"], 0)
        rotor["inertia"] = .02
        heavier = balance.calculate(data)["surge"]
        self.assertGreater(heavier["rows"][0]["rpmA"], wave["rows"][0]["rpmA"])
        self.assertEqual(heavier["protection"]["status"], "CLEAR")
        data["surge"]["minimum"] = 3.5
        self.assertEqual(balance.calculate(data)["surge"]["protection"]["status"], "PENDING")
        pump["motion"]["target"] = 50
        with self.assertRaisesRegex(ValueError, "rotor"):
            balance.calculate(data)

    def test_air_admission_keeps_mass_until_exhaust(self):
        tap = balance.transient.Tap(dict(kind="AIR", dn=25, setting=0, liters=0), 2, 101, .01)
        self.assertLess(tap.flow(-1), 0)
        self.assertEqual(tap.mass, 0)
        tap.flow(-1, True)
        self.assertGreater(tap.volume, 0)
        for _ in range(100):
            tap.flow(3, True)
        self.assertEqual(tap.volume, 0)

    def test_invalid_initial_vapor_and_bad_design_requests(self):
        data = self.scenario()
        data["nodes"][1]["motion"] = dict(delay=.01)
        data["surge"].update(protect=True)
        with self.assertRaisesRegex(ValueError, "wave"):
            balance.calculate(data)
        data["surge"].update(separation=True)
        data["pipes"][0].update(lengths=[50]+[1]*7+[50], rises=[45]+[0]*7+[-45], coefficients=[0]*9)
        with self.assertRaisesRegex(ValueError, "initialVapor"):
            balance.calculate(data)


class CrossCheck(unittest.TestCase):
    def test_loop_after_reroute_and_remote_branch(self):
        data = dict(mode="PRESSURE", nodes=[_node("SOURCE", 3), _node("JOINT"), _node("FLOW", 2, 1)],
                    pipes=[_edge(0, 1), _edge(0, 1), _edge(1, 2, 1)])
        base = balance.calculate(data)
        self.assertAlmostEqual(base["pipes"][0]["flow"], 1)
        self.assertAlmostEqual(base["pipes"][2]["flow"], 2)
        self.assertAlmostEqual(base["cost"], 360)
        self.assertAlmostEqual(base["minBar"], 3 - (1+hydro.loss(.001,.05,10,1.5e-6,0)
            + hydro.loss(.002,.05,10,1.5e-6,0))/hydro.BAR)
        data["pipes"][0].update(lengths=[3,.15,1,.15,4,.15,1,.15,3], rises=[0]*9,
                                coefficients=[0,.75,0,.75,0,.75,0,.75,0], elbow=8)
        after = balance.calculate(data)
        self.assertLess(after["pipes"][0]["flow"], 1)
        self.assertGreater(after["pipes"][1]["flow"], 1)
        self.assertAlmostEqual(after["pipes"][0]["loss"],after["pipes"][1]["loss"],5)
        self.assertAlmostEqual(after["pipes"][2]["flow"], 2)
        self.assertLess(after["bars"][2],base["bars"][2])
        self.assertAlmostEqual(after["cost"], 416)
        self.assertLess(after["residual"], 1e-5)
        data["pipes"][0]["elbow"] = None
        self.assertIsNone(balance.calculate(data)["cost"])

    def test_two_supplies_signed_flow(self):
        data = dict(mode="PRESSURE", nodes=[_node("SOURCE", 3), _node("FLOW", 2), _node("SOURCE", 3)],
                    pipes=[_edge(0, 1), _edge(1, 2)])
        result = balance.calculate(data)
        self.assertAlmostEqual(result["pipes"][0]["flow"],1,5)
        self.assertAlmostEqual(result["pipes"][1]["flow"],-1,5)

    def test_sanitary_tee(self):
        data = dict(mode="GRAVITY", nodes=[_node("FLOW",.18,.4), _node("JOINT",0,.2),
                    _node("FLOW",.09,.4), _node("OUTLET")],
                    pipes=[_edge(0,1,-.2),_edge(2,1,-.2),_edge(3,1,.2)])
        r = balance.calculate(data)
        self.assertIsNone(r["minBar"])
        self.assertAlmostEqual(r["pipes"][2]["flow"],-.27)
        self.assertGreater(r["pipes"][2]["capacity"],.27)
        self.assertAlmostEqual(r["pipes"][2]["loss"],.2)
        data["nodes"][2]["value"] = 100
        self.assertEqual(balance.calculate(data)["pipes"][2]["issue"],"capacity")

    def test_network_must_be_complete(self):
        data = dict(mode="PRESSURE", nodes=[_node("SOURCE",3), _node("JOINT")],pipes=[_edge(0,1)])
        with self.assertRaisesRegex(ValueError,"open"):
            balance.calculate(data)
        data["pipes"][0]["lengths"]=[float("nan")]
        with self.assertRaisesRegex(ValueError,"input"):
            balance.calculate(data)
        data["pipes"]=[_edge(0,-1)]
        with self.assertRaisesRegex(ValueError,"ports"):
            balance.calculate(data)


class HydraulicsTest(unittest.TestCase):
    def test_embedded_elbow_uses_the_flow_on_its_side_of_the_tee(self):
        a,tap,p,b,c=(0,0,0),(5,0,0),(6,0,0),(10,0,0),(5,5,0)
        main=run(a,b,start=["SOURCE",3],end=["FLOW",1])
        main.update(points=[a,p,b],bendK=[(p,.8)])
        rows=hydro.solve({"A":main,"B":run(tap,c,end=["FLOW",2])},[("A","B",tap,tap)])
        expected=hydro.loss(.003,.05,5,.0000015,0)+hydro.loss(.001,.05,5,.0000015,.8)
        self.assertAlmostEqual(rows["A"]["loss"],expected,10)

    def test_alternative_rebalances_a_parallel_network_without_editing_inputs(self):
        compare=import_module("water_addon.cad_route_water")
        a,b=(0,0,0),(10,0,0)
        items={"A":run(a,b,start=["SOURCE",3],end=["FLOW",2]),"B":run(a,b)}
        links=[("A","B",a,a),("A","B",b,b)]
        base=compare.measure("A",[a,b],None,compare.inputs({}),items,links)
        choice=compare.measure("A",[a,(4,0,0),(5,1,0),(6,0,0),b],
            dict(elbows=[[1,3]],angle=45,coefficient=.8),compare.inputs(dict(rate=10,price45=3)),items,links)
        self.assertAlmostEqual(base["flow"],1)
        self.assertLess(choice["flow"],base["flow"])
        self.assertGreater(choice["loss"],base["loss"])
        self.assertAlmostEqual(choice["cost"],83)
        self.assertIsNone(base["cost"])
        self.assertEqual(items["A"]["points"],[a,b])
        self.assertNotIn("bendK",items["A"])

    def test_sanitary_capacity_is_not_a_demand_and_unknown_prices_are_not_zero(self):
        compare=import_module("water_addon.cad_route_water")
        a,b=(0,0,2),(10,0,1.8)
        settings=compare.inputs(dict(mode="GRAVITY",bore=50,flow=10,rate=0))
        row=compare.measure("A",[a,b],None,settings,{"A":run(a,b)},[])
        self.assertIn("capacity",row["issues"])
        self.assertLess(row["capacity"],row["flow"])
        self.assertNotIn("loss",row)
        self.assertNotIn("velocity",row)
        self.assertEqual(row["cost"],0)
        for params in [dict(k45=-1),dict(rate=float("inf")),dict(flow=True),dict(mode="DUCT")]:
            with self.assertRaises(ValueError):
                compare.inputs(params)

    def test_reference_laminar_and_fitting(self):
        # Hagen–Poiseuille, independent of any friction-factor approximation.
        q, d = 0.000001, 0.05
        expected = 128 * hydro.NU * 100 * q / (math.pi * hydro.G * d**4)
        self.assertAlmostEqual(hydro.loss(q, d, 100, 0.0001, 0), expected, 12)
        self.assertAlmostEqual(hydro.loss(-q, d, 100, 0.0001, 0), -expected, 12)
        self.assertAlmostEqual(
            hydro.loss(0.001, d, 0, 0, 0.8), 0.8 * (0.001 / (math.pi * 0.025**2)) ** 2 / (2 * 9.80665)
        )
        self.assertAlmostEqual(hydro.friction(100000, 0.001), 0.02234, 4)

    def test_elevation_residual_and_safety_limits(self):
        a, b = (0, 0, 0), (0, 0, 15)
        p = run(a, b, start=["SOURCE", 2], end=["FLOW", 1], maxSpeed=0.4)
        result = hydro.solve({"A": p}, [])["A"]
        self.assertEqual(result["issues"], ["fast", "pressure"])
        self.assertAlmostEqual(result["bar"], 2 - (15 + result["loss"]) * 998.2 * 9.80665 / 1e5)

    def test_tee_tap_and_different_flows(self):
        a, p, b, c = (0, 0, 0), (5, 0, 0), (10, 0, 0), (5, 5, 0)
        members = {"A": run(a, b, start=["SOURCE", 3], end=["FLOW", 1]), "B": run(p, c, end=["FLOW", 2])}
        result = hydro.solve(members, [("A", "B", p, p)])
        self.assertAlmostEqual(result["A"]["flow"], 3)
        self.assertAlmostEqual(result["B"]["flow"], 2)
        self.assertAlmostEqual(
            result["A"]["loss"], sum(hydro.loss(q, 0.05, 5, 0.0000015, 0) for q in (0.003, 0.001))
        )

    def test_parallel_loop_balances_and_gravity_rejects_loops(self):
        a, b = (0, 0, 0), (10, 0, 0)
        items = {"A": run(a, b, start=["SOURCE", 3], end=["FLOW", 2]), "B": run(a, b)}
        links = [("A", "B", a, a), ("A", "B", b, b)]
        rows = hydro.solve(items, links)
        self.assertAlmostEqual(rows["B"]["flow"], 1)
        self.assertAlmostEqual(rows["A"]["loss"], rows["B"]["loss"])
        for p in items.values():
            p["water"]["mode"] = "GRAVITY"
        items["A"]["water"]["start"] = ["OUTLET", 0]
        with self.assertRaisesRegex(ValueError, "loop"):
            hydro.solve(items, links)

    def test_missing_and_disconnected_inputs(self):
        p = run((0, 0, 0), (1, 0, 0), start=["SOURCE", 3])
        with self.assertRaisesRegex(ValueError, "open"):
            hydro.solve({"a": p}, [])
        p["water"]["bore"] = 62
        with self.assertRaisesRegex(ValueError, "input"):
            hydro.solve({"a": p}, [])
        p["water"] = None
        with self.assertRaisesRegex(ValueError, "missing"):
            hydro.solve({"a": p}, [])

    def test_manning_half_full_and_reverse_discharge(self):
        capacity, v = hydro.manning(0.1, 0.02, 0.013, 0.5)
        self.assertAlmostEqual(v, 0.025 ** (2 / 3) * math.sqrt(0.02) / 0.013)
        self.assertAlmostEqual(capacity, v * math.pi * 0.1**2 / 8)
        p = run(
            (0, 0, 0),
            (10, 0, 0.2),
            mode="GRAVITY",
            bore=100,
            fill=75,
            minimumGrade=2,
            manning=0.013,
            minSpeed=0.5,
            start=["OUTLET", 0],
            end=["FLOW", capacity * 1000],
        )
        p["widthMm"] = 110
        result = hydro.solve({"P": p}, [])["P"]
        self.assertEqual(result["issues"], [])
        self.assertAlmostEqual(result["fill"], 50, 5)
        p["water"]["end"][1] = 100
        self.assertIn("capacity", hydro.solve({"P": p}, [])["P"]["issues"])
        p["points"].reverse()
        self.assertIn("uphill", hydro.solve({"P": p}, [])["P"]["issues"])

    def test_pump_curve_orientation_and_pressure(self):
        a, b, c, d = [(i, 0, 0) for i in range(4)]
        parts = {
            "a": run(a, b, start=["SOURCE", 2]),
            "b": run(c, d, end=["FLOW", 2]),
            "p": dict(
                category="IfcPump", k=0, ports=[b, c], pump=dict(rated=2, head=20, shut=25, efficiency=70)
            ),
        }
        links = [("b", "p", c, c), ("p", "a", b, b)]
        rows = hydro.solve(parts, links)
        self.assertAlmostEqual(rows["p"]["gain"], 20)
        self.assertAlmostEqual(rows["p"]["power"], 998.2 * 9.80665 * 0.002 * 20 / 700)
        self.assertAlmostEqual(rows["b"]["inletBar"], rows["a"]["bar"] + 20 / hydro.BAR)
        parts["p"]["pump"]["reverse"] = True
        with self.assertRaisesRegex(ValueError, "reversePump"):
            hydro.solve(parts, links)
        parts["p"]["pump"]["reverse"] = False
        parts["b"]["water"]["end"][1] = 6
        with self.assertRaisesRegex(ValueError, "pumpRange"):
            hydro.solve(parts, links)

    def test_bajante_accumulates_branches_and_reports_limit(self):
        a, b, c, d = (0, 0, 9), (0, 0, 6), (0, 0, 0), (10, 0, 6.2)
        opts = dict(mode="GRAVITY", manning=0.013, fill=75, minSpeed=0.6, minimumGrade=1)
        stack = run(a, c, **opts, start=["FLOW", 3], end=["OUTLET", 0])
        branch = run(d, b, **opts, start=["FLOW", 6])

        def row():
            return hydro.solve({"s": stack, "b": branch}, [("s", "b", b, b)])["s"]

        self.assertAlmostEqual(row()["flow"], 9)
        self.assertEqual(row()["stackOD"], 125)
        self.assertIn("stackSmall", row()["issues"])
        branch["water"]["start"][1] = 500
        self.assertIn("stackLimit", row()["issues"])
        self.assertNotIn("stackOD", row())

    def test_joukowsky_and_downsurge(self):
        surge = import_module("water_addon.cad_design").surge
        args = [100, 0, 0.1, 1, 20, 0.00001, 1000]
        fast = surge(*args, 0, 0.5)
        self.assertAlmostEqual(fast[1][2] - fast[0][2], 998.2 * 1000 * 1 / 1e5)
        slow = surge(*args, 2, 3)
        self.assertLess(max(r[4] for r in slow), max(r[4] for r in fast))
        trip = surge(*args, 0.1, 0.5, 20)
        self.assertAlmostEqual(trip[-1][1], 20 - 20 / hydro.BAR)
        self.assertAlmostEqual(trip[-1][2], trip[0][2])
        with self.assertRaises(ValueError):
            surge(*args, 2, 1)


network = import_module("water_addon.cad_network_surge")


def branched():
    a, b, c, d, e, f, g, h = [(x, 0, 0) for x in (0, 10, 11, 21, 22, 32, 33, 43)]
    tap, end = (21, 1, 0), (21, 11, 0)
    pieces = dict(
        inlet=run(a, b, start=["SOURCE", 5]),
        pump=dict(
            category="IfcPump", ports=[b, c], k=0.2, pump=dict(rated=1, head=10, shut=14, efficiency=80)
        ),
        main=run(c, d),
        tee=dict(category="IfcPipeFitting", ports=[d, e, tap], k=0.4),
        lateral=run(tap, end, end=["FLOW", 0.4]),
        line=run(e, f),
        valve=dict(category="IfcValve", ports=[f, g], k=2),
        tail=run(g, h, end=["FLOW", 0.6]),
    )
    links = [
        (i, j, p, p)
        for i, j, p in [
            ("inlet", "pump", b),
            ("pump", "main", c),
            ("main", "tee", d),
            ("line", "tee", e),
            ("lateral", "tee", tap),
            ("valve", "line", f),
            ("valve", "tail", g),
        ]
    ]
    return pieces, links


class NetworkTest(unittest.TestCase):
    def test_conservation_device_characteristics_and_delay(self):
        parts, links = branched()
        result = network.simulate(parts, links, {"valve": (0.02, 0)}, 1000, 0.12)
        self.assertEqual(set(result["rows"]), set(parts))
        rows = result["trace"]
        for t in sorted(set(r[0] for r in rows)):
            block = [r for r in rows if r[0] == t]
            self.assertAlmostEqual(sum(r[7] for r in block if r[1] == "tee"), 0, 7)
            for r in block:
                if t < 0.02:
                    self.assertAlmostEqual(r[3], next(x[3] for x in rows if x[2] == r[2]), 7)
                if r[1] == "valve" and t >= 0.02:
                    self.assertEqual(r[7], 0)
                if r[1] == "pump":
                    self.assertGreaterEqual(r[7], 0)
                if r[1] == "lateral" and t < 0.03:
                    self.assertAlmostEqual(r[7], 0.4, 7)
        self.assertGreater(result["rows"]["lateral"]["high"] - result["rows"]["lateral"]["low"], 0.1)

    def test_terminal_closure_matches_joukowsky(self):
        p = run((0, 0, 0), (100, 0, 0), start=["SOURCE", 12], end=["FLOW", 1])
        trace = network.simulate({"pipe": p}, [], {"pipe": (0, 0)}, 1000, 0.4)["trace"]
        self.assertAlmostEqual(
            trace[1][4] - trace[0][4], 998.2 * 1000 * 0.001 / (math.pi * 0.025**2) / 1e5, 6
        )
        self.assertAlmostEqual(trace[1][8], 0, 7)

    def test_combined_events_and_limits(self):
        parts, links = branched()
        r = network.simulate(parts, links, {"pump": (0, 0.01), "valve": (0.1, 0.03)}, 1000, 0.2)
        self.assertLess(r["rows"]["main"]["low"], 5)
        self.assertTrue(all(q[7] >= 0 for q in r["trace"] if q[1] == "pump"))
        for event in ({"main": (0, 0)}, {"valve": (0, 2)}, {}):
            with self.assertRaisesRegex(ValueError, "event"):
                network.simulate(parts, links, event, 1000, 0.1)
        with self.assertRaisesRegex(ValueError, "resolution"):
            network.simulate(parts, links, {"pump": (0, 0)}, 3000, 120)

    def test_loop_and_reverse_pipe(self):
        a, b, c = (0, 0, 0), (10, 0, 0), (20, 0, 0)
        parts = {"a": run(a, b, start=["SOURCE", 5]), "b": run(b, a), "c": run(b, c, end=["FLOW", 1])}
        links = [("a", "b", a, a), ("a", "b", b, b), ("a", "c", b, b)]
        result = network.simulate(parts, links, {"c": (0, 0.04)}, 1000, 0.25)
        self.assertAlmostEqual(result["rows"]["a"]["high"], result["rows"]["b"]["high"], 6)
        self.assertAlmostEqual(result["trace"][1][7], -0.5, 6)

    def test_pump_in_loop_redistributes_flow(self):
        a, b, c, d = (0, 0, 0), (100, 0, 0), (101, 0, 0), (201, 0, 0)
        parts = {
            "p": dict(
                category="IfcPump", ports=[b, c], k=0.5, pump=dict(rated=1, head=1, shut=2, efficiency=70)
            ),
            "up": run(a, b, start=["SOURCE", 8]),
            "down": run(c, d, end=["FLOW", 1.3]),
            "bypass": run(a, d),
        }
        links = [("p", "up", b, b), ("p", "down", c, c), ("up", "bypass", a, a), ("down", "bypass", d, d)]
        result = network.simulate(parts, links, {"p": (0.1, 0.2)}, 1000, 1)
        first = {r[1]: r[7] for r in result["trace"] if r[0] == 0}
        self.assertAlmostEqual(first["up"] + first["bypass"], 1.3, 6)
        self.assertGreater(result["rows"]["bypass"]["peakFlow"], first["bypass"])
        self.assertTrue(all(r[7] >= 0 for r in result["trace"] if r[1] == "p"))


class SupplyAndCavitationTests(unittest.TestCase):
    def test_equal_total_head_different_elevations_and_three_supplies(self):
        hub = (0, 0, 0)
        pieces = {"load": run(hub, (0, 10, 0), end=["FLOW", 3])}
        links = []
        for n, point in enumerate(((10, 0, 0), (-10, 0, 0), (0, -8, 6))):
            key = str(n)
            pieces[key] = run(point, hub, start=["SOURCE", 3 - point[2] / hydro.BAR])
            links.append(("load", key, hub, hub))
        state = {}
        rows = hydro.solve(pieces, links, state=state)
        for i in range(3):
            self.assertAlmostEqual(rows[str(i)]["flow"], 1, 4)
        self.assertEqual(len(state["sources"]), 3)
        r = network.simulate(pieces, links, {"load": (0.02, 0)}, 1000, 0.08)
        self.assertEqual(r["sourceCount"], 3)
        for t, uid, _, a, *_ in r["trace"]:
            if uid != "load":
                self.assertAlmostEqual(a, pieces[uid]["water"]["start"][1], 9)

    def test_backfed_pump_closes_and_unconnected_sources_fail(self):
        pieces, links = branched()
        pieces["lateral"]["water"]["end"] = ["SOURCE", 7]
        r = network.simulate(pieces, links, {"pump": (0, 0)}, 1000, 0.05)
        self.assertEqual(r["rows"]["pump"]["peakFlow"], 0)
        self.assertAlmostEqual(r["rows"]["lateral"]["peakFlow"], 0.6, 5)
        pieces["other"] = run((5, 7, 0), (7, 12, 0), start=["SOURCE", 9], end=["FLOW", 1])
        with self.assertRaisesRegex(ValueError, "ports"):
            hydro.solve(pieces, links)

    def test_gravity_rejects_second_discharge(self):
        pipe = run((0, 0, 1), (10, 0, 0), mode="GRAVITY", start=["OUTLET", 0], end=["OUTLET", 0])
        with self.assertRaisesRegex(ValueError, "source"):
            hydro.solve({"a": pipe}, [])

    def test_absolute_threshold_and_void_balance_until_rejoining(self):
        a, b, c, d = (0, 0, 0), (10, 0, 0), (11, 0, 0), (21, 0, 0)
        parts = {
            "a": run(a, b, start=["SOURCE", 1.01]),
            "v": dict(category="IfcValve", ports=[b, c], k=0.5),
            "b": run(c, d, end=["SOURCE", 1]),
        }
        links = [("a", "v", b, b), ("b", "v", c, c)]
        r = network.simulate(
            parts, links, {"v": (0.01, 0)}, 1000, 0.12, samples=10000, atmosphere=72, vapor_pressure=2.4
        )
        self.assertEqual(r["stride"], 1)
        self.assertAlmostEqual(r["vaporBar"], -0.696)
        self.assertGreater(r["rows"]["v"]["collapses"], 0)
        self.assertGreater(r["rows"]["v"]["high"], 1.01)
        self.assertTrue(all(x["low"] >= -0.69600001 for x in r["rows"].values()))
        # Device pocket in litres must equal the time integral of the
        # downstream minus upstream liquid flux (including the collapse step).
        balance = 0
        for i in range(0, len(r["trace"]), 3):
            left, right, valve = r["trace"][i : i + 3]
            balance += (right[7] - left[8]) * r["step"]
            self.assertAlmostEqual(valve[9], balance, 9)
            if valve[9] > 1e-10:
                self.assertAlmostEqual(min(valve[3:5]), -0.696)
        self.assertAlmostEqual(valve[9], r["rows"]["v"]["vaporEndL"])
        self.assertEqual(valve[10], r["rows"]["v"]["collapses"])

    def test_negative_gauge_alone_does_not_form_vapor(self):
        p = run((0, 0, 0), (10, 0, 0), start=["SOURCE", 0.3], end=["FLOW", 0.15])
        r = network.simulate({"a": p}, [], {"a": (0, 0)}, 1000, 0.07)
        self.assertLess(r["rows"]["a"]["low"], 0)
        self.assertEqual(r["rows"]["a"]["vaporPeakL"], 0)
        self.assertEqual(r["rows"]["a"]["collapses"], 0)
        for pressure in (float("nan"), 0, 101.325):
            with self.assertRaisesRegex(ValueError, "absolute"):
                network.simulate({"a": p}, [], {"a": (0, 0)}, 1000, 0.07, vapor_pressure=pressure)
        p["points"].insert(1, (5, 0, 20))
        with self.assertRaisesRegex(ValueError, "initialVapor"):
            network.simulate({"a": p}, [], {"a": (0, 0)}, 1000, 0.07)


guards = import_module("water_addon.cad_surge_devices")


class SurgeEquipmentTest(unittest.TestCase):
    def device(self, kind, **extra):
        return guards.Device(dict(kind=kind, dn=40, cd=0.65, **extra), 2e5, 101.325, 2.339, 0.001)

    def test_tank_balance_and_reversal(self):
        t = self.device("TANK", liters=100, precharge=1, exponent=1.2)
        initial = t.gas
        self.assertAlmostEqual(initial, 0.1 * (201325 / 301325) ** (1 / 1.2))
        high = t.step(5e5, 1e8)
        self.assertTrue(2e5 < high < 5e5)
        self.assertAlmostEqual(initial - t.gas, (5e5 - high) / 1e8 * 0.001, 10)
        low = t.step(0, 1e8)
        self.assertGreater(low, 0)
        self.assertTrue(0 < t.gas < t.vessel)
        with self.assertRaises(ValueError):
            self.device("TANK", liters=100, precharge=3, exponent=1.2)

    def test_relief_progressive_opening_and_discharge(self):
        t = self.device("RELIEF", setting=3, full=4)
        self.assertEqual(t.step(3e5, 1e8), 3e5)
        high = t.step(5e5, 1e8)
        q = (5e5 - high) / 1e8
        self.assertAlmostEqual(q, t.summary()["dischargeL"], 8)
        self.assertAlmostEqual(q, t.coef * min(1, (high - 3e5) / 1e5) * math.sqrt(2 * high / 998.2), 8)
        self.assertGreater(high, 3e5)

    def test_air_choking_and_mass(self):
        self.assertAlmostEqual(guards.air_flux(101325, 40000), guards.air_flux(101325, 10000))
        t = self.device("AIR", outDn=20)
        self.assertGreater(t.step(-5e4, 1e8), -5e4)
        self.assertGreater(t.mass, 0)
        t.step(1e5, 1e8)
        self.assertAlmostEqual(t.mass, t.stats["airInKg"] - t.stats["airOutKg"])
        self.assertGreater(t.stats["airOutKg"], 0)

    def test_proposal_uses_same_grid_and_reports_unmet_limits(self):
        parts = dict(pipe=run((0, 0, 0), (100, 0, 0), start=["SOURCE", 3], end=["FLOW", 1]))
        scenario = dict(
            events={"pipe": (0, 0.02)}, wave=1000, duration=0.35, atmosphere=101.325, vapor_pressure=2.339
        )
        plan, a, b = guards.design(parts, [], scenario, "pipe", dict(TANK=0.95), -0.2, 4)
        self.assertEqual(a["step"], b["step"])
        self.assertLess(plan["after"]["high"], plan["before"]["high"])
        self.assertEqual(plan["after"]["high"] > 4, "maximum" in plan["flags"])
        with self.assertRaises(ValueError):
            guards.design(parts, [], scenario, "pipe", dict(AIR=0.6), 1, 4)

    def test_moderate_closure_satisfies_both_limits(self):
        parts = dict(pipe=run((0, 0, 0), (100, 0, 0), start=["SOURCE", 3], end=["FLOW", 1]))
        scenario = dict(
            events={"pipe": (0, 0.05)}, wave=1000, duration=0.35, atmosphere=101.325, vapor_pressure=2.339
        )
        plan, _, _ = guards.design(parts, [], scenario, "pipe", dict(TANK=0.95), -0.2, 4)
        self.assertFalse(plan["flags"])
        self.assertGreater(plan["before"]["high"], 8)
        self.assertLess(plan["after"]["high"], 4)
        self.assertEqual(plan["after"]["cavitating"], 0)
