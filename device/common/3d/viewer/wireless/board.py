"""The board of the wireless page (pcba.py), with finishes for J6 and its M12 nut as its own part."""
import numpy as np
import pcba
from glb import finish
from housing import BOARD, BOARD_DX, BOARD_Z, FRONT, J6_NUT, J6_NUT_BORE, M12_AXIS, ORIGIN

FINISH = {'M12 nickel': finish([.52, .55, .57], .79, .33),
          'J6 insulator': finish([.019, .024, .027], .04, .57),
          'M12 contacts': finish([.84, .52, .134], .72, .31),
          'O-ring': finish([.027, .031, .032], .01, .78)}
# J6's model has no colours: its faces take a finish by position (y along the M12 axis, r, z).
NUT_FACES, NUT_THICKNESS = 38, J6_NUT[1] - J6_NUT[0]


def j6_finish(y, r, z):
    if y.min() >= J6_NUT[0] - .001 and y.max() <= J6_NUT[1] + .001 and r.min() > J6_NUT_BORE:
        return 'nut'
    if y.max() < -6 and r.max() < 3.8:
        return 'M12 contacts'
    if y.min() < -7 and r.max() < 4.91:
        return 'J6 insulator'
    if y.min() >= -3.701 and y.max() <= -2.199 and r.max() > 6:
        return 'O-ring'
    if y.min() < -.49 or z.max() < 9.4:
        return 'M12 nickel'
    return 'J6 insulator'


def j6(parts):
    """J6 by finish, and its nut moved out to the front wall as fitted."""
    body, nut = [], []
    for m, xyz, n, f in parts:
        assert m is None, 'the J6 model has colours now: use them or revise j6_finish'
        name = j6_finish(xyz[:, 1], np.hypot(xyz[:, 0]-BOARD_DX, xyz[:, 2]-M12_AXIS), xyz[:, 2])
        (nut if name == 'nut' else body).append(('M12 nickel' if name == 'nut' else name, xyz, n, f))
    y = np.concatenate([xyz[:, 1] for _, xyz, _, _ in nut])
    assert len(nut) == NUT_FACES and abs(np.ptp(y)-NUT_THICKNESS) < .01, (len(nut), np.ptp(y))
    shift = np.array([0, FRONT-y.max(), 0])
    return body, [(m, xyz+shift, n, f) for m, xyz, n, f in nut]


def add_board(view):
    """Add PCBA and M12_NUT to the page model, a glb.Writer."""
    nut = []

    def body(parts):
        kept, taken = j6(parts)
        nut.extend(taken)
        return kept

    pcba.add_board(view, BOARD, ORIGIN, (BOARD_DX, 0, BOARD_Z), finishes=FINISH, special={'J6': body})
    view.node('M12_NUT', pcba.merge(nut), root=True)
