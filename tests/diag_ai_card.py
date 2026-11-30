r"""Find what makes the AI card crash on open, on this PC (not a unit test).

    python tests\diag_ai_card.py            run every variant twice, each in its own process
    python tests\diag_ai_card.py <variant>  one process: a second dock bar for ~10 s, the AI card opened 4 times

Reads the real settings and usage cache, saves nothing, leaves the taskbar alone.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / 'app'
VARIANTS = ['base', 'nomotion', 'noglass', 'noactivate', 'noadapt', 'nopoll', 'noglassfix', 'claudeonly',
            'nobackdrop', 'grabafterpaint']


def child(variant: str) -> int:
    import faulthandler
    faulthandler.enable()
    sys.path.insert(0, str(HERE))
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication
    from dockline import look as L, motion, suitetheme as theme, win
    from dockline.card import Card
    from dockline.config import Config, folder
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    theme.install(app)
    app.removeEventFilter(theme._wheels())
    app.setFont(L.font(14))
    if variant != 'noglassfix':
        from dockline import glassfix
        glassfix.install()
    saved = json.loads((folder() / 'settings.json').read_text('utf-8'))
    cfg = Config(None)                                  # never saved
    cfg.update({k: v for k, v in saved.items() if k not in ('hide_taskbar', 'startup', 'autohide')})
    cfg['hide_taskbar'] = False
    cfg['autohide'] = False
    if variant == 'noglass':
        cfg['look'] = 'black'
    if variant == 'claudeonly':
        cfg['ai_enabled'] = ['claude']
        cfg['ai_pair'] = ['claude']
    if variant == 'nomotion':
        motion.on = lambda: False
    if variant == 'noactivate':
        win.activate = lambda hwnd: None
        Card.activateWindow = lambda self: None
    if variant == 'noadapt':
        L.words_at = lambda painter, rect, color: (color, None)
    if variant == 'nobackdrop':
        L.frosted_behind = lambda where: None
    if variant == 'grabafterpaint':
        real_grow = Card.grow

        def later(self):
            self.repaint()
            real_grow(self)
        Card.grow = later
    from dockline.dock import Dock
    dock = Dock(cfg)
    if variant == 'nopoll':
        dock.ai.stop()
    dock.show()
    tile = next(t for t in dock.tiles if t.ID == 'ai_limits')
    count = {'n': 0}

    def click():
        if tile.card is not None:
            tile.card.close()
        elif count['n'] < 4:
            count['n'] += 1
            Card.closed_at = 0.0
            print(f'{variant}: open {count["n"]}', flush=True)
            tile.click(tile.rect().center())
        else:
            print(f'{variant}: survived', flush=True)
            win.terminate(0)
        QTimer.singleShot(1200, click)

    QTimer.singleShot(2500, click)
    QTimer.singleShot(30000, lambda: win.terminate(3))
    return app.exec()


def main() -> int:
    chosen = VARIANTS
    if len(sys.argv) > 1 and sys.argv[1] == '--only':
        chosen = sys.argv[2:]
    elif len(sys.argv) > 1:
        return child(sys.argv[1])
    results = {}
    for variant in chosen:
        for attempt in range(2):
            started = time.monotonic()
            done = subprocess.run([sys.executable, '-X', 'faulthandler', __file__, variant],
                                  capture_output=True, text=True, timeout=60)
            code = done.returncode & 0xFFFFFFFF
            verdict = 'survived' if code == 0 else ('CRASHED' if code == 0xC0000005 else f'exit {code:#x}')
            results.setdefault(variant, []).append(verdict)
            print(f'{variant:15} try {attempt + 1}: {verdict} ({time.monotonic() - started:.0f} s)', flush=True)
            if code not in (0,):
                tail = (done.stdout + done.stderr).strip().splitlines()[-25:]
                print('    ' + '\n    '.join(tail), flush=True)
    print(json.dumps(results, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
