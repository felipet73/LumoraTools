"""Rectangular, four-node Mindlin shells. Global XY, upward normal, kN and m."""

from functools import lru_cache
from math import sqrt

import numpy as np

from .frame_sparse import add


def mesh(slabs, surfaces, bars, nodes, joint, identity, tol):
    """Conforming subdivisions. Existing beams retain their physical end releases."""
    cells = []
    occupied = set()
    for s in slabs:
        if not s.get("shell"):
            continue
        name, n, z = s["name"], s["shell"], s["level"]
        if type(n) is not int or not 2 <= n <= 8:
            raise ValueError("Usa entre 2 y 8 divisiones por paño · " + name)
        area = sum((b-a)*(d-c) for (a,b),(c,d) in s["panels"])
        surface = surfaces[name]
        # Map the original physical area (including small offsets from the
        # beams' axes) to the analytical plan without losing any gravity load.
        loads = [q * surface["area"] / area for q in surface["loads"]]
        for (a,b),(c,d) in s["panels"]:
            if min(b-a, d-c) / n <= tol or max(b-a,d-c) > 10 * min(b-a,d-c):
                raise ValueError("Revisa el tamaño y la proporción del paño · " + name)
            def lines(lo, hi):
                return [lo] + [round(lo + (hi-lo)*i/n, 9) for i in range(1,n)] + [hi]
            xs, ys = lines(a,b), lines(c,d)
            for y, v in zip(ys, ys[1:]):
                for x, u in zip(xs, xs[1:]):
                    ids = [joint([px, py, z]) for px, py in ((x,y),(u,y),(u,v),(x,v))]
                    if tuple(ids) in occupied:
                        raise ValueError("Láminas superpuestas · " + name)
                    occupied.add(tuple(ids))
                    for i in ids:
                        if name not in nodes[i]["members"]:
                            nodes[i]["members"].append(name)
                        nodes[i]["_plate"] = True
                        nodes[i]["neighbors"].extend(j for j in ids if i != j)
                    cells.append(dict(id=identity("shell", name, *(nodes[i]["id"] for i in ids)),
                                      name=name, nodes=ids, fc=s.get("fc", 28.0), t=s["size"][2],
                                      dx=u-x, dy=v-y, loads=loads, storage=surface["storage"]))
    if not cells:
        return []
    for cell in cells:
        first, _, third, _ = cell["nodes"]
        a, c, z = nodes[first]["xyz"]
        b, d, _ = nodes[third]["xyz"]
        for j, node in enumerate(nodes):
            x, y, level = node["xyz"]
            if level == z and a <= x <= b and c <= y <= d and j not in cell["nodes"]:
                raise ValueError("Malla incompatible. Alinea los nudos y las divisiones · " + cell["name"])
    split_bars(bars,nodes,identity,tol)
    return cells


def split_bars(bars, nodes, identity, tol, *, vertical=False):
    split = []
    for bar in bars:
        k = bar["axis"]
        if k == 2 and not vertical:
            split.append(bar)
            continue
        a, b = bar["start"], bar["end"]
        cuts = sorted((node["xyz"][k], i) for i, node in enumerate(nodes)
                      if all(node["xyz"][d] == a[d] for d in range(3) if d != k)
                      and a[k] <= node["xyz"][k] <= b[k])
        for (x,i),(y,j) in zip(cuts, cuts[1:]):
            if y-x <= tol:
                raise ValueError("Nudos de malla demasiado próximos · " + bar["name"])
            for index in (i,j):
                if bar["name"] not in nodes[index]["members"]:
                    nodes[index]["members"].append(bar["name"])
            nodes[i]["neighbors"].append(j)
            nodes[j]["neighbors"].append(i)
            part = dict(bar, i=i, j=j, length=y-x, patches=[], top=bar["top"] and j == bar["j"],
                        start=nodes[i]["xyz"], end=nodes[j]["xyz"],
                        id=identity("bar", nodes[i]["id"], nodes[j]["id"]))
            if "released" in part:
                part["released"] = [v for v in bar["released"] if (i == bar["i"] if v < 6 else j == bar["j"])]
            split.append(part)
    bars[:] = split


@lru_cache(maxsize=128)
def element(dx, dy, t, fc):
    """MITC4 edge-interpolated shear, bilinear membrane and drilling compatibility.

    Rotations follow the right hand rule. M is positive when the lower face is
    in tension. Returned resultants are 2x2 Gauss means, not nodal extrema.
    """
    E, nu = 4.7e6 * sqrt(fc), .2
    G = E / (2 * (1+nu))
    D = E / (1-nu**2) * np.array([[1,nu,0], [nu,1,0], [0,0,(1-nu)/2]])
    material = np.zeros((8,8))
    material[:3,:3] = D*t
    material[3:6,3:6] = D*t**3/12
    material[6:,6:] = np.eye(2)*G*t*5/6
    a = np.array([-1.,1,1,-1])
    b = np.array([-1.,-1,1,1])
    k = np.zeros((24,24))
    average = np.zeros((8,24))
    for r in (-1/sqrt(3), 1/sqrt(3)):
        for s in (-1/sqrt(3), 1/sqrt(3)):
            x, y = a*(1+b*s)/(2*dx), b*(1+a*r)/(2*dy)
            N = (1+a*r)*(1+b*s)/4
            B = np.zeros((8,24))
            B[0,0::6], B[1,1::6] = x, y
            B[2,0::6], B[2,1::6] = y, x
            B[3,4::6], B[4,3::6] = -x, y
            B[5,4::6], B[5,3::6] = -y, x
            B[6,2::6], B[6,4::6] = x, (1+b*s)/4
            B[7,2::6], B[7,3::6] = y, -(1+a*r)/4
            spin = np.zeros(24)
            spin[0::6], spin[1::6], spin[5::6] = -y/2, x/2, -N
            k += (B.T @ material @ B + G*t*np.outer(spin, spin)) * (dx*dy/4)
            average += material @ B / 4
    return k, average


def assemble(cells, K, F, weights):
    recovery = []
    for cell in cells:
        indices = np.array(cell["nodes"])
        dofs = (indices[:,None] * 6 + np.arange(6)).ravel()
        k, average = element(cell["dx"], cell["dy"], cell["t"], cell["fc"])
        if cell.get("plane","XY") != "XY":
            # U horizontal, V vertical. W = U cross V. Transform translations
            # and rotations, then recover all eight resultants in local U,V.
            u = np.eye(3)[int(cell["plane"] == "YZ")]
            v = np.eye(3)[2]
            transform = np.kron(np.eye(8), np.array([u,v,np.cross(u,v)]))
            k = transform.T @ k @ transform
            average = average @ transform
        add(K, dofs, k)
        lump = np.array(cell["loads"]) * (cell["dx"] * cell["dy"] / 4)
        F[indices*6+2, :5] -= lump
        weights[indices,0] += lump[0]
        if cell["storage"]:
            weights[indices,1] += .25 * lump[1]
        recovery.append((cell, dofs, average))
    return recovery
