# Pinch calibration: sample thumb-index distance every 0.5s for 30s while
# the user holds an open hand, then a pinch. Non-blocking via run() so the
# UI keeps rendering. Read the two plateaus from build_log.txt afterwards.
def _sample(i):
    d = float(op('/project1/pinch_dist')[0])
    p = float(op('/project1/gesture_state')['pinch'])
    log(f'cal {i:02d}: dist={d:.4f} pinch={p}')


for i in range(60):
    run('args[0](args[1])', _sample, i, delayFrames=i * 30)

log('calibration started: 60 samples over ~30s')
