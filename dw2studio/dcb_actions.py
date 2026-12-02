"""Card Battle motions -> DW2 battle places (the DW3 action model of dw3_actions).

A DCB battle model has eight motions (dcb.MOTION_ROLES, native_source ids 1-8):
  1 standby (loops)  2-4 the card's attacks ⭘ / △ / ✕  5 hit  6 leaves (meaning not certain)
  7 knocked out (ends on the ground)  8 appears (grows from nothing)
Every default says where it comes from; places DCB has no motion for stay 'open' (standby) so the
editor shows them instead of a silent guess.
"""
from . import dw3_actions as A

IDLE, ATTACKS, HIT, LEAVE, DOWN, APPEAR = 1, (2, 3, 4), 5, 6, 7, 8
SYMBOLS = ('⭘', '△', '✕')


def defaults(source, places, attacks=()):
    table = A.motion_table(source)
    idle = IDLE if IDLE in table else min(table)
    out = {('A', 0): A.single(table, idle, 'data', 'Standby: Card-Battle-Bewegung 0 (wiederholt sich ganz)')}
    if HIT in table:
        out[('B', 0)] = A.single(table, HIT, 'auto', 'Card Battle kennt keine Verteidigung. Nächste Entsprechung: '
                                 'Treffer (Bewegung 4), danach Standby', end='hold')
        out[('C', 0)] = A.single(table, HIT, 'auto', 'Fallen, erster Sprung: Treffer (Bewegung 4)', end='hold')
    if DOWN in table:
        n = table[DOWN]['frames']
        half = max(0, n // 2 - 1)
        out[('C', 1)] = {'segments': [{'motion': DOWN, 'start': 0, 'end': half, 'repeat': 1}], 'end': 'hold',
                         'loop_segment': 0, 'loop_frame': 0, 'status': 'auto',
                         'reason': 'Zweiter Sprung: erste Hälfte der Niederlage (Bewegung 6)'}
        out[('C', 2)] = {'segments': [{'motion': DOWN, 'start': half, 'end': n - 1, 'repeat': 1}], 'end': 'hold',
                         'loop_segment': 0, 'loop_frame': 0, 'status': 'auto',
                         'reason': 'Landung / Liegen: zweite Hälfte der Niederlage (Bewegung 6)'}
        out[('K', 0)] = A.single(table, DOWN, 'data', 'K.o.: Niederlage (Card-Battle-Bewegung 6), bleibt liegen')
    for place, motion, symbol, name in zip('FGH', ATTACKS, SYMBOLS, list(attacks) + [''] * 3):
        if motion in table:
            label = f'„{name}“' if name else ''
            out[(place, 0)] = A.single(table, motion, 'data', f'Attacke {symbol} {label} aus der Karte '
                                       f'(Card-Battle-Bewegung {motion - 1}), danach Standby'.replace('  ', ' '))
    for act in out.values():
        if act:
            A._smooth_cuts(source, table, act)
    for place, before in ((('C', 1), ('C', 0)), (('C', 2), ('C', 1)), (('K', 0), ('C', 2))):
        a = out.get(before)
        if out.get(place) and a:
            s = a['segments'][-1]
            out[place]['enter'] = [s['motion'], s['end']]
    result = {}
    for place in places:
        act = out.get(place)
        if act is None:
            why = {('J', 0): 'Card Battle hat kein Aufstehen', ('I', 0): 'Card Battle hat keine Siegerpose'}.get(
                place, A.ROLES.get(place, 'Feld-Animation, nicht im Kampf'))
            act = dict(out[('A', 0)], status='open', reason=f'Noch ungeklärt: {why}. Vorläufig Standby; im '
                       'Animationseditor eine Bewegung wählen (z. B. 8 = Erscheinen oder 6 = Abgang)')
        result[place] = act
    return result
