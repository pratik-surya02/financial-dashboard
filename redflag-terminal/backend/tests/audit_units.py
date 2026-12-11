"""Audit: for every active flag, does the evaluator's unit and test type match what the thresholds are written in?
And are the Green / Yellow bounds ordered consistently (Green stricter than Yellow)?"""
import re, sys, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import engine

def thr_unit(t):
    t = (t or '').lower()
    for u, pat in (('bps', r'bps'), ('pp', r'\bpp\b'), ('pts', r'\bpts?\b'), ('days', r'days?'), ('qtrs', r'quarters?'), ('yrs', r'years?'),
                   ('x', r'\d\s*x\b'), ('%', r'%')):
        if re.search(pat, t):
            return u
    return 'num'

def eff_unit(spec):
    if spec.test == 'REL': return '%'
    if spec.test == 'DB': return 'bps'
    return {'%chg': '%'}.get(spec.unit, spec.unit or 'num')

issues = collections.defaultdict(list)
seen = set()
for f in engine.FLAGS:
    if f['applies'] != 'Yes': continue
    s = engine.SPEC_OF[f['id']]
    if not s or s.kind != 'calc': continue
    key = (engine._rep[f['formula']], f['g'], f['y'])
    if key in seen: continue
    seen.add(key)
    tu, eu = thr_unit(f['g'] + ' ' + f['y']), eff_unit(s)
    ok = tu == eu or (tu == 'num' and eu in ('x', '', 'num')) or (tu == 'x' and eu in ('', 'num')) or (tu == '%' and eu == 'pp' and 'pp' not in (f['g'] or ''))
    change_word = 'change' in (f['g'] or '').lower()
    if change_word and s.test == 'L' and not s.grade:
        issues['threshold says Change but evaluator grades a level'].append((f['id'], f['name'], f['g']))
    if not ok and not s.grade:
        issues[f'unit mismatch: threshold {tu} vs evaluator {eu}'].append((f['id'], f['name'], f['g']))
    g, y = engine._cond(f['g']), engine._cond(f['y'])
    if g and y and not s.grade:
        if g[0] in '≤<' and y[0] in '≤<' and y[1] < g[1]: issues['Yellow bound stricter than Green'].append((f['id'], f['g'], f['y']))
        if g[0] in '≥>' and y[0] in '≥>' and y[1] > g[1]: issues['Yellow bound stricter than Green'].append((f['id'], f['g'], f['y']))
        if (g[0] in '≤<') != (y[0] in '≤<'): issues['Green and Yellow point in different directions'].append((f['id'], f['g'], f['y']))
print(f'checked {len(seen)} distinct formula/threshold combinations')
for k, v in issues.items():
    print(f'\n## {k}: {len(v)}')
    for x in v[:60]: print('  ', x)
