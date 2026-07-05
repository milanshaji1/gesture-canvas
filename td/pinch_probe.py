# Diagnose the pinch chain: which op is broken and what the Logic CHOP
# convert menu actually offers.
for name in ('sel_index', 'sel_thumb', 'pinch_delta', 'pinch_dist', 'pinch_on'):
    o = op(f'/project1/{name}')
    log(f'{name}: chans={[c.name for c in o.chans()]} '
        f'vals={[round(float(c), 4) for c in o.chans()]} '
        f'n_inputs={len(o.inputs)} err={o.errors()!r}')

logic = op('/project1/pinch_on')
log(f'convert menu: {list(logic.par.convert.menuNames)} '
    f'current={logic.par.convert.eval()!r}')
log(f'bound pars: {[(p.name, p.eval()) for p in logic.pars() if "bound" in p.name.lower()]}')
