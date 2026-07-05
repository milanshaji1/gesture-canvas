# Fix the pinch chain: discover the real Math CHOP menu tokens, apply them,
# set the Logic CHOP to bound mode, verify the resulting channels.
sub = op('/project1/pinch_delta')
dist = op('/project1/pinch_dist')
logic = op('/project1/pinch_on')

log(f'chopop menu: {list(sub.par.chopop.menuNames)}')
log(f'chanop menu: {list(dist.par.chanop.menuNames)}')

sub_tok = next(t for t in sub.par.chopop.menuNames if 'sub' in t.lower())
len_tok = next(t for t in dist.par.chanop.menuNames if 'len' in t.lower())
sub.par.chopop = sub_tok
dist.par.chanop = len_tok
logic.par.convert = 'bound'

log(f'applied: chopop={sub_tok!r} chanop={len_tok!r} convert=bound')
log(f'pinch_delta chans: {[c.name for c in sub.chans()]}')
log(f'pinch_dist chans: {[c.name for c in dist.chans()]}')
log(f'pinch_on chans: {[c.name for c in logic.chans()]}')
log(f'gesture_state chans: {[c.name for c in op("/project1/gesture_state").chans()]}')
