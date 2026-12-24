"""The board of the main page (pcba.py), with its shunt and terminals as their own parts."""
import numpy as np
import pcba
from housing import BOARD, BOARD_DX, BOARD_DY

TERMINAL_HEIGHT = 40.  # J6 has the shunt and two terminal models; only the terminals are taller
ALLOY_BOTTOM = 7.5  # the copper bars and the sense pins start lower than the alloy strip


def terminal(parts):
    """A terminal model, which has no colours: PA, with the stud and the base in nickel."""
    out = []
    for m, xyz, n, f in parts:
        assert m is None, 'the terminal model has colours now: use them'
        c = xyz[f].mean(1)
        bright = ((42.99 < c[:, 2]) & (c[:, 2] < 58.795) & (np.abs(c[:, 0]-124.75) < 6)) | (c[:, 2] < 10.49)
        out += [(name, xyz, n, f[mask]) for name, mask in (('nickel', bright), ('PA', ~bright)) if mask.any()]
    return out


def add_board(view):
    """Add PCBA, SHUNT and TERMINALS to the page model, a glb.Writer."""
    shunt, terminals = [], []

    def j6(parts):
        if max(xyz[:, 2].max() for _, xyz, _, _ in parts) > TERMINAL_HEIGHT:
            terminals.extend(terminal(parts))
        else:
            shunt.extend(('gunmetal' if xyz[:, 2].min() > ALLOY_BOTTOM else 'copper', xyz, n, f)
                         for _, xyz, n, f in pcba.merge(parts))
        return []

    def header(parts):
        assert all(m is None for m, *_ in parts), 'the header models have colours now: use them'
        return [('conn', *g) for _, *g in parts]

    # As housing.board_location().
    pcba.add_board(view, BOARD, '0x0mm', (BOARD_DX, -BOARD_DY, 0), 90, special={'J1': header, 'J2': header, 'J6': j6})
    view.node('SHUNT', pcba.merge(shunt), root=True)
    view.node('TERMINALS', pcba.merge(terminals), root=True)
