"""Runs the EMerge runner of RFsim, with the faces of its ports kept apart, and with EMerge 2 or 3.

RFsim makes the face of a port 10 heights of the board wider than its line, on each side. Where two ports are closer than that, the faces lie over each other:
one gets a piece of the other, and EMerge finds no mode on what is left ("You assigned the wrong materials to geometries"). Here each face ends just before the middle between the two. What is left between them is a metal wall on both sides, so each face stays closed.
"""
import inspect
import json
import os
import sys
import types

import numpy as np

C0 = 299792458 / (2 * np.pi)           # Hz for each rad/m

WALL = 0.05         # of the distance of two ports: from the middle between them to the face of each


def apart(void, k, own, others):
    """The void of a port, ended before the middle to each port whose void it touches. k: the axis across its line, own: its place there, others: [(place there, void)]."""
    lo, hi = void[k], void[k + 3]
    for at, v in others:
        if at != own and all(void[i] < v[i + 3] and v[i] < void[i + 3] for i in range(3)):
            end = own + (0.5 - WALL) * (at - own)
            lo, hi = (max(lo, end), hi) if at < own else (lo, min(hi, end))
    return tuple(lo if i == k else hi if i == k + 3 else x for i, x in enumerate(void))


def with_ports_apart(wave_port, ports):
    """RFsim's `_wave_port`, which knows only its own port, for a board with these ports."""
    def new(p, *rest):
        got = wave_port(p, *rest)
        if got is None or isinstance(got, str):                             # a lumped port, and why
            return got
        void, (origin, u, v) = got
        k = 1 if p["direction"][0] else 0
        near = []
        for q in ports:
            if q["number"] != p["number"] and q.get("direction") and bool(q["direction"][0]) == bool(k):
                other = wave_port(q, *rest)
                if other is not None and not isinstance(other, str):
                    near.append((q["xy"[k]], other[0]))
        void = apart(void, k, p["xy"[k]], near)
        origin, u = list(origin), list(u)
        origin[k], u[k] = void[k], void[k + 3] - void[k]
        return void, (tuple(origin), tuple(u), v)
    return new


def for_emerge_3(emerge_runner, port_class):
    """RFsim 5143601 was written for EMerge 2.8.9. EMerge 3 looks by itself whether the face of a port has several materials, and takes the index of the wanted mode as a value of the port."""
    if "mixed_materials" in inspect.signature(port_class.__init__).parameters:
        return                                                              # EMerge 2
    init = port_class.__init__

    def new(self, *args, mixed_materials=None, **kw):
        init(self, *args, **kw)

    def search(mw, neff):
        for port in mw.bc.oftype(port_class):
            if port.port_number in neff:
                port.target_neff = float(neff[port.port_number])
    port_class.__init__ = new
    port_class._predict_beta2 = predicted
    emerge_runner._mode_search = search


def predicted(port, k0):
    """The square of the wave number of each mode of a port, expected from the two nearest frequencies that are solved. Instead of EMerge 3.1's own.

    EMerge first solves a port at the mean of all frequencies. In a sweep of 21 that is the one in the middle, but for rounding: 3250000000.0000005 and 3250000000.0 Hz.
    Its slope between these two is noise. It then takes the mode for one that does not propagate, and without a word keeps the mode of the middle for all that follow:
    0.5 GHz on a plain line came out at -8.9 instead of -0.06 dB. Two frequencies this close count as one here."""
    out = []
    for track in port._tracks:
        near = sorted(track, key=lambda k: abs(k - k0))
        k1, other = near[0], next((k for k in near if abs(k - near[0]) > 1e-6 * near[0]), None)
        slope = port._ermur if other is None else (track[k1][0] - track[other][0]) / (k1 ** 2 - other ** 2)
        out.append(track[k1][0] + slope * (k0 ** 2 - k1 ** 2))
    return np.array(out)


def own_modes(sweep):
    """The sweep of EMerge 3, which must have solved the mode of each wave port at each frequency. The line of a board has one at all of them, so another one is an error."""
    def checked(self, *args, **kw):
        # It builds the equations of all frequencies before it solves the first ones: 4 at a time need less memory, and give the same
        data = sweep(self, *args, **{"frequency_groups": 4, **kw})
        for port in self.bc.boundary_conditions:
            for k0, modes in (port.available_modes.items() if hasattr(port, "_tracks") else ()):
                if any(abs(m.k0 - k0) > 1e-6 * k0 for m in modes):
                    raise SystemExit("EMerge used the mode of port %d at %.4g GHz for %.4g GHz. The result is wrong and was not kept" % (port.port_number, modes[0].k0 * C0 / 1e9, k0 * C0 / 1e9))
        return data
    return checked


def old_far_field(field_class):
    """The far field in the order of EMerge 2, which RFsim reads: E, H and the power apart, and in 3D the angle phi before theta."""
    if not hasattr(field_class, "_farfield"):
        return                                                              # EMerge 2
    grid = field_class.farfield_3d

    def cut(self, theta, phi, faces, origin=None, syms=None):
        return self._farfield(np.ravel(theta), np.ravel(phi), faces, origin=origin, syms=syms)

    def turned(self, *args, **kw):
        return types.SimpleNamespace(_E=np.swapaxes(grid(self, *args, **kw)._E, 1, 2))
    field_class.farfield, field_class.farfield_3d = cut, turned


if __name__ == "__main__":
    sys.path.insert(0, os.environ["RFSIM_PLUGINS_DIR"])
    import emerge_runner
    model, out = map(os.path.abspath, sys.argv[1:3])
    os.environ.update(EMERGE_BASE_PATH=out, EMERGE_STD_LOGLEVEL="WARNING")  # as the runner does, before the first import
    from emerge._emerge.physics.microwave.bcs.port_bcs import ModalPort
    from emerge._emerge.physics.microwave.microwave_3d import Microwave3D
    from emerge._emerge.physics.microwave.microwave_data import MWField
    for_emerge_3(emerge_runner, ModalPort)
    old_far_field(MWField)
    Microwave3D.run_sweep = own_modes(Microwave3D.run_sweep)
    with open(model) as f:
        emerge_runner._wave_port = with_ports_apart(emerge_runner._wave_port, json.load(f)["ports"])
    emerge_runner.main(model, out)
