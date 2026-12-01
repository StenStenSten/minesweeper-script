"""Screen-only Minesweeper helper for Advanced Research 2.0.0.
Windows: python vintage_minesweeper.py
No game memory access. Optional exact-probability guesses. No right-clicks/chording.
"""
import os
import sys
import traceback

if __name__ == "__main__":
    print("Vintage Story Minesweeper solver v4.1 starting...", flush=True)
    print(f"Running file: {__file__}", flush=True)
import time
from pathlib import Path
import ctypes
import threading
import numpy as np
from PIL import Image, ImageDraw
from scipy.optimize import milp, Bounds, LinearConstraint
from scipy.sparse import lil_matrix

HIDDEN, FLAG = -1, -2
COLORS = np.array([[38,89,243], [25,140,25], [217,30,30], [25,25,140],
                   [140,25,25], [12,127,127], [25,25,25], [102,102,102]])
OPEN_BG = np.array([189,189,184])
CLOSED_BG = np.array([204,204,199])

class Stop(Exception):
    pass

def near(pixels, color, tolerance):
    return np.max(np.abs(pixels-color), axis=-1) <= tolerance

def classify(tile):
    a = np.asarray(tile, dtype=np.int16)
    if a.size == 0:
        raise Stop('Empty tile crop')
    op = near(a, OPEN_BG, 4).mean()
    cl = near(a, CLOSED_BG, 4).mean()
    # Use the middle half to tolerate a few pixels of calibration error.
    hh,ww=a.shape[:2]
    core=a[hh//4:hh-hh//4,ww//4:ww-ww//4]
    if op >= .42 and op > cl + .25:
        counts = np.array([near(a, c, 14).sum() for c in COLORS])
        candidates = np.flatnonzero(counts >= max(2, a.shape[0]*a.shape[1]*.012))
        # Antialiased black 7 can contain grey pixels matching 8.
        if set(candidates)=={6,7}:
            return 7
        if len(candidates) == 1:
            return int(candidates[0])+1
        if len(candidates) == 0 and op >= .83 and near(core,OPEN_BG,4).mean() >= .99:
            return 0
    elif cl >= .36 and cl > op + .25:
        if near(a, [225,20,20], 15).sum() >= 3 and near(a, [25,25,25], 15).sum() >= 2:
            return FLAG
        if cl >= .82 and near(core,CLOSED_BG,4).mean() >= .99 and np.min(a) > 85:
            return HIDDEN
    raise Stop('Unrecognized tile; refusing to click')

def read_board(img, xs, ys):
    dx, dy = xs[1]-xs[0], ys[1]-ys[0]
    a = np.empty((len(ys),len(xs)), dtype=np.int8)
    for r,y in enumerate(ys):
        for c,x in enumerate(xs):
            box = (round(x-dx*.27), round(y-dy*.27), round(x+dx*.27)+1, round(y+dy*.27)+1)
            try:
                a[r,c] = classify(img.crop(box).convert('RGB'))
            except Stop as exc:
                raise Stop(f'Row {r+1}, column {c+1}: {exc}') from None
    return a

def solve(board, total):
    # Treat user flags as unknown, not as proof of mines.
    h,w=board.shape
    hidden = set(map(tuple,np.argwhere(board<0)))
    if not 0 <= total <= len(hidden):
        raise Stop('Mine total incompatible with visible board')
    clues=[]; frontier=set()
    for r,c in np.argwhere(board>=0):
        cells = {(rr,cc) for rr in range(max(0,r-1),min(h,r+2))
                 for cc in range(max(0,c-1),min(w,c+2))} & hidden
        n=int(board[r,c])
        if not 0 <= n <= len(cells):
            raise Stop(f'Impossible clue at row {r+1}, column {c+1}')
        if cells:
            clues.append((cells,n)); frontier.update(cells)
    outside=hidden-frontier
    if not hidden: return set(),set()
    variables=sorted(frontier); lookup={p:i for i,p in enumerate(variables)}
    n=len(variables)+bool(outside)
    A=lil_matrix((len(clues)+1,n),dtype=float)
    rhs=[]
    for i,(cells,value) in enumerate(clues):
        for p in cells: A[i,lookup[p]]=1
        rhs.append(value)
    A[-1,:]=1; rhs.append(total)
    A=A.tocsr(); rhs=np.array(rhs,dtype=float)
    constraint=LinearConstraint(A,rhs,rhs)
    lo=np.zeros(n); hi=np.ones(n)
    if outside: hi[-1]=len(outside)
    def feasible(low,high):
        res=milp(np.zeros(n), integrality=np.ones(n), bounds=Bounds(low,high),
                 constraints=constraint, options={'time_limit':3.0})
        if res.status == 2: return None
        if res.status != 0 or res.x is None:
            raise Stop(f'Solver did not prove a result (status {res.status})')
        x=np.rint(res.x).astype(int)
        if np.any(x<low) or np.any(x>high) or not np.array_equal(A@x,rhs):
            raise Stop('Solver returned an invalid assignment')
        return x
    model=feasible(lo,hi)
    if model is None: raise Stop('Clues are inconsistent; check screen recognition and mine count')
    safe=set(); mines=set()
    for i,p in enumerate(variables):
        l,u=lo.copy(),hi.copy()
        l[i]=u[i]=1-model[i]
        if feasible(l,u) is None:
            (mines if model[i] else safe).add(p)
    if outside:
        if model[-1]==0:
            l=lo.copy(); l[-1]=1
            if feasible(l,hi) is None: safe.update(outside)
        elif model[-1]==len(outside):
            u=hi.copy(); u[-1]-=1
            if feasible(lo,u) is None: mines.update(outside)
    return safe,mines

def probabilities(board, total, timeout=20.0, node_limit=2000000):
    """Exact marginal mine probabilities, assuming uniformly random valid layouts.

    Enumerate connected clue components, then weight their mine counts by the
    number of compatible layouts elsewhere (including unconstrained squares).
    Flags are not assumed correct. Abort rather than approximate on a large search.
    """
    from math import comb
    from fractions import Fraction
    deadline = time.monotonic() + timeout
    h, w = board.shape
    hidden = set(map(tuple, np.argwhere(board < 0)))
    if not 0 <= total <= len(hidden):
        raise Stop('Mine total incompatible with board')
    equations = {}
    links = {p: [] for p in hidden}
    for r,c in np.argwhere(board >= 0):
        cells = frozenset((rr,cc) for rr in range(max(0,r-1),min(h,r+2))
                          for cc in range(max(0,c-1),min(w,c+2)) if (rr,cc) in hidden)
        n = int(board[r,c])
        if not 0 <= n <= len(cells) or (cells in equations and equations[cells] != n):
            raise Stop('Inconsistent clues; cannot calculate probabilities')
        if cells: equations[cells] = n
    eq = list(equations.items())
    for i,(cells,n) in enumerate(eq):
        for p in cells: links[p].append(i)
    frontier = {p for p in hidden if links[p]}
    outside = hidden - frontier
    pending = set(frontier)
    components = []
    nodes = 0
    while pending:
        seed = pending.pop(); stack = [seed]; cells = {seed}; ids = set()
        while stack:
            p = stack.pop()
            for i in links[p]:
                if i in ids: continue
                ids.add(i)
                for q in eq[i][0] - cells:
                    cells.add(q); pending.discard(q); stack.append(q)
        # Most constrained variables first. Propagate forced values at every node.
        variables = sorted(cells, key=lambda p: (-len(links[p]), p))
        lookup = {p:i for i,p in enumerate(variables)}
        local = [(tuple(lookup[p] for p in eq[i][0]),eq[i][1]) for i in sorted(ids)]
        m = len(variables)
        counts = [0]*(m+1)
        mine_counts = [[0]*(m+1) for _ in range(m)]
        def dfs(a):
            nonlocal nodes
            nodes += 1
            if nodes > node_limit or (nodes % 128 == 0 and time.monotonic() > deadline):
                raise Stop('Exact probability search exceeded its limit; no risky click made')
            a = a.copy()
            changed = True
            while changed:
                changed = False
                for indices, target in local:
                    unknown = [i for i in indices if a[i] == -1]
                    need = target - sum(a[i] == 1 for i in indices)
                    if need < 0 or need > len(unknown): return
                    if unknown and (need == 0 or need == len(unknown)):
                        val = int(need != 0)
                        for i in unknown: a[i] = val
                        changed = True
            k = a.count(1)
            if k > total or k + a.count(-1) < total - (len(hidden)-m): return
            if -1 not in a:
                counts[k] += 1
                for i,v in enumerate(a):
                    if v: mine_counts[i][k] += 1
                return
            i = a.index(-1)
            a[i] = 0; dfs(a)
            a[i] = 1; dfs(a)
        dfs([-1]*m)
        if not any(counts): raise Stop('No valid mine arrangements in a clue component')
        components.append((variables, counts, mine_counts))
    def convolve(a,b):
        out = [0]*min(total+1, len(a)+len(b)-1)
        for i,x in enumerate(a):
            if x:
                for j,y in enumerate(b[:max(0,len(out)-i)]):
                    if y: out[i+j] += x*y
        return out
    dist = [c[1] for c in components]
    n = len(outside)
    off = [comb(n,k) for k in range(min(n,total)+1)]
    prefix = [[1]]
    for d in dist: prefix.append(convolve(prefix[-1],d))
    suffix = [None]*(len(dist)+1); suffix[-1] = off
    for i in range(len(dist)-1,-1,-1): suffix[i] = convolve(dist[i],suffix[i+1])
    all_counts = convolve(prefix[-1],off)
    denom = all_counts[total] if total < len(all_counts) else 0
    if not denom: raise Stop('No valid layouts for the supplied total mine count')
    def weighted(a,b):
        return sum(x*b[total-i] for i,x in enumerate(a) if 0 <= total-i < len(b))
    result = {}
    for i,(variables,counts,mine_counts) in enumerate(components):
        rest = convolve(prefix[i],suffix[i+1])
        for p,counts1 in zip(variables,mine_counts):
            result[p] = Fraction(weighted(counts1,rest),denom)
    if n:
        off_one = [0]+[comb(n-1,k-1) for k in range(1,min(n,total)+1)]
        p = Fraction(weighted(prefix[-1],off_one),denom)
        result.update({q:p for q in outside})
    if sum(result.values()) != total:
        raise Stop('Probability consistency check failed; no risky click made')
    return result


def choose_guess(board, total):
    probs = probabilities(board,total)
    candidates = [p for p in probs if board[p] == HIDDEN and probs[p] < 1]
    if not candidates: raise Stop('No unflagged square with a chance of being safe')
    # Equal risk: prefer a square adjacent to more unopened cells, for information.
    h,w = board.shape
    def info(p):
        r,c = p
        return sum(board[rr,cc] < 0 for rr in range(max(0,r-1),min(h,r+2))
                   for cc in range(max(0,c-1),min(w,c+2)))
    p = min(candidates, key=lambda p: (probs[p], -info(p), p))
    return p, probs[p]


def preview(img,xs,ys,board,safe,mines,path):
    scale=2
    out=img.resize((img.width*scale,img.height*scale)); d=ImageDraw.Draw(out)
    rad=max(5,int(min(xs[1]-xs[0],ys[1]-ys[0])*.28*scale))
    for r,c in np.ndindex(board.shape):
        x,y=round(xs[c]*scale),round(ys[r]*scale)
        if board[r,c]>=0:
            # Small corner label is the recognized number (including zero).
            d.text((x-rad*1.4,y-rad*1.5),str(board[r,c]),fill='black',stroke_width=1,stroke_fill='white')
        elif board[r,c]==FLAG:
            d.text((x-rad,y-rad),'F',fill='black',stroke_width=1,stroke_fill='white')
        elif (r,c) in safe or (r,c) in mines:
            color='#087f38' if (r,c) in safe else '#b51e29'
            d.ellipse((x-rad,y-rad,x+rad,y+rad),fill=color,outline='white',width=2)
            d.text((x-3,y-6),'+' if (r,c) in safe else 'X',fill='white')
    out.save(path)


def snap_grid(img, p, q, w, h):
    # The mod draws a solid RGB(46,46,46) frame around the board.
    # Use the manually selected centers only to locate that frame.
    a = np.asarray(img.convert('RGB'), dtype=np.int16)
    dx = (q[0]-p[0])/(w-1); dy = (q[1]-p[1])/(h-1)
    left, right = p[0]-dx/2, q[0]+dx/2
    top, bottom = p[1]-dy/2, q[1]+dy/2
    mask = near(a, [46,46,46], 5)
    mx0, mx1 = round(left+dx), round(right-dx)
    my0, my1 = round(top+dy), round(bottom-dy)
    if mx0 < 0 or my0 < 0 or mx1 > img.width or my1 > img.height:
        raise Stop('Approximate board extends outside the screen')
    def edge(expected, step, scores, inner_high):
        lo=max(0,round(expected-step*.55)); hi=min(len(scores),round(expected+step*.55)+1)
        hits=np.flatnonzero(scores[lo:hi]>=.85)+lo
        if len(hits)==0 or np.any(np.diff(hits)>1):
            raise Stop('Could not locate a unique board frame; check calibration')
        return int(hits[-1]+1 if inner_high else hits[0])
    vs=mask[my0:my1,:].mean(axis=0); hs=mask[:,mx0:mx1].mean(axis=1)
    l=edge(left,dx,vs,True); r=edge(right,dx,vs,False)
    t=edge(top,dy,hs,True); b=edge(bottom,dy,hs,False)
    sx=(r-l)/w; sy=(b-t)/h
    if min(sx,sy)<14 or abs(sx/sy-1)>.035:
        raise Stop('Detected frame does not match selected board dimensions')
    xs=l+(np.arange(w)+.5)*sx; ys=t+(np.arange(h)+.5)*sy
    if max(abs(xs[0]-p[0]),abs(xs[-1]-q[0]))>dx*.40 or max(abs(ys[0]-p[1]),abs(ys[-1]-q[1]))>dy*.40:
        raise Stop('Detected frame too far from the selected centers')
    return (l,t,r-l,b-t),xs-l,ys-t


def save_scan_debug(img,xs,ys):
    base=Path(__file__).resolve().parent
    img.save(base/'minesweeper_debug.png')
    out=img.resize((img.width*2,img.height*2)); d=ImageDraw.Draw(out)
    for r,y in enumerate(ys):
        for c,x in enumerate(xs):
            x,y2=round(x*2),round(y*2)
            d.line((x-3,y2,x+3,y2),fill='magenta',width=2)
            d.line((x,y2-3,x,y2+3),fill='magenta',width=2)
            d.text((x-10,y2-12),f'{r+1},{c+1}',fill='black',stroke_width=1,stroke_fill='white')
    out.save(base/'minesweeper_debug_grid.png')
    print(f'Diagnostic images saved in {base}',flush=True)



def save_solver_debug(img, xs, ys, board, total, error, base=None):
    base = Path(base) if base is not None else Path(__file__).resolve().parent
    img.save(base / 'minesweeper_debug.png')
    # Label EVERY cell with what the recognizer actually read, not a proposed move.
    out = img.resize((img.width * 2, img.height * 2))
    d = ImageDraw.Draw(out)
    for r, c in np.ndindex(board.shape):
        x, y = round(xs[c] * 2), round(ys[r] * 2)
        value = int(board[r, c])
        label = '?' if value == HIDDEN else 'F' if value == FLAG else str(value)
        d.text((x-10, y-16), label, fill='black', stroke_width=1, stroke_fill='white')
    out.save(base / 'minesweeper_debug_readings.png')
    rows = [' '.join('?' if v == HIDDEN else 'F' if v == FLAG else str(int(v)) for v in row) for row in board]
    header = (f'Error: {error}\nTotal mines entered: {total}\n'
              f'Open cells: {np.count_nonzero(board >= 0)}\n'
              f'Flags: {np.count_nonzero(board == FLAG)}\n'
              f'Unopened including flags: {np.count_nonzero(board < 0)}\n')
    (base / 'minesweeper_debug.txt').write_text(header + '\n' + '\n'.join(rows) + '\n', encoding='utf-8')
    print(header, flush=True)
    print(f'Saved minesweeper_debug.png, minesweeper_debug_readings.png and minesweeper_debug.txt in {base}', flush=True)


def main():
    if sys.platform!='win32': raise Stop('This screen controller is for Windows.')
    try: ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try: ctypes.windll.user32.SetProcessDPIAware()
        except Exception: pass
    import pyautogui as pg
    pg.FAILSAFE=True; pg.PAUSE=.05
    u=ctypes.windll.user32
    u.GetForegroundWindow.restype=ctypes.c_void_p
    def key(code): return bool(u.GetAsyncKeyState(code)&0x8000)
    F7,F8,F9=0x76,0x77,0x78
    abort=threading.Event()
    def monitor_abort():
        while not abort.is_set():
            if key(F9): abort.set(); return
            time.sleep(.02)
    threading.Thread(target=monitor_abort,daemon=True).start()
    def emergency():
        if abort.is_set() or key(F9): raise Stop('F9 emergency stop')
    def wait_f8():
        while key(F8): emergency(); time.sleep(.03)
        while not key(F8): emergency(); time.sleep(.03)
        while key(F8): emergency(); time.sleep(.03)
    mode=input('Difficulty [expert/medium/easy/hard] (expert): ').strip().lower() or 'expert'
    sizes={'easy':(9,9,10),'medium':(16,16,40),'hard':(24,16,70),'expert':(30,16,99)}
    if mode not in sizes: raise Stop('Unknown difficulty')
    w,h,default=sizes[mode]
    total=int(input(f'TOTAL mines, including flags [{default}]: ').strip() or default)
    guess_mode=input('Guess mode [assisted/automatic/safe] (assisted): ').strip().lower() or 'assisted'
    if guess_mode not in ('assisted','automatic','safe'): raise Stop('Unknown guess mode')
    print('\nSwitch to the game. Hover over the CENTER of the TOP-LEFT tile, press F8.',flush=True)
    wait_f8(); p=pg.position(); hwnd=u.GetForegroundWindow()
    print('\aNow hover over the CENTER of the BOTTOM-RIGHT tile, press F8.',flush=True)
    wait_f8(); q=pg.position()
    if hwnd!=u.GetForegroundWindow(): raise Stop('Game window changed during calibration')
    dx=(q.x-p.x)/(w-1); dy=(q.y-p.y)/(h-1)
    if min(dx,dy)<14 or abs(dx/dy-1)>.12: raise Stop('Grid geometry is not plausible; redo calibration')
    x0=round(p.x-dx*.5); y0=round(p.y-dy*.5)
    x1=round(q.x+dx*.5); y1=round(q.y+dy*.5)
    sw,sh=pg.size()
    if x0<0 or y0<0 or x1>sw or y1>sh: raise Stop('Board must be fully visible on primary monitor')
    full=pg.screenshot().convert('RGB')
    try:
        region,xs,ys=snap_grid(full,tuple(p),tuple(q),w,h)
    except Stop:
        full.crop((max(0,x0-15),max(0,y0-15),min(sw,x1+15),min(sh,y1+15))).save(Path(__file__).resolve().with_name('minesweeper_debug.png'))
        print('Saved minesweeper_debug.png with approximate board area.',flush=True)
        raise
    x0,y0,_,_=region
    print(f'Frame aligned: {region}',flush=True)
    def check_focus():
        emergency()
        if u.GetForegroundWindow()!=hwnd: raise Stop('Game lost focus; no further clicks')
    def capture():
        check_focus()
        return pg.screenshot(region=region).convert('RGB')
    last_scan_image = None
    def scan():
        nonlocal last_scan_image
        img=capture()
        try:
            board = read_board(img,xs,ys)
            last_scan_image = img
            return board
        except Stop:
            save_scan_debug(img,xs,ys)
            raise
    def checked_solve(board):
        try:
            return solve(board,total)
        except Stop as exc:
            if last_scan_image is not None:
                save_solver_debug(last_scan_image,xs,ys,board,total,exc)
            raise
    def stable():
        a=scan(); time.sleep(.15); b=scan()
        if not np.array_equal(a,b): raise Stop('Board not stable; retry')
        return b
    def monotonic(old,new):
        if np.any((old>=0)&(old!=new)) or np.any((old==FLAG)&(new!=FLAG)):
            raise Stop('Previously revealed tiles or flags changed; possible board movement/reset')
    b=stable()
    if not np.any(b>=0): raise Stop('No open clues; manually open first square before running')
    safe,mines=checked_solve(b)
    if any(b[p]==FLAG for p in safe): raise Stop('A player flag is provably safe; manually remove it first')
    path=Path(__file__).resolve().with_name('minesweeper_preview.png')
    preview(capture(),xs,ys,b,safe,mines,path)
    print(f'Preview: {path}\n{len(safe)} safe, {len(mines)} mines. NO CLICKS YET.',flush=True)
    print('Inspect preview: green = safe, red = mine; small labels = detected clues. If aligned and correct, close preview, return to game and press F8. F9 aborts.',flush=True)
    os.startfile(str(path)); wait_f8(); check_focus()
    if not np.array_equal(b,stable()): raise Stop('Board differs from approved preview; restart')
    print('Running. F8 pauses/resumes. F9 stops. Move mouse to top-left screen corner for fail-safe.',flush=True)
    def pause_check():
        emergency()
        if key(F8):
            while key(F8): emergency(); time.sleep(.03)
            print('Paused. F8 resumes; F9 stops.',flush=True)
            wait_f8(); check_focus()
    opened=0
    guesses=0
    while True:
        pause_check(); check_focus(); cur=stable(); monotonic(b,cur); b=cur
        if np.count_nonzero(b<0)==total:
            print('All non-mine tiles appear open. Check the reward in game.'); return
        safe,mines=checked_solve(b)
        if any(b[p]==FLAG for p in safe): raise Stop('A player flag is provably safe; manually remove it first')
        guess_board = None
        if not safe:
            if guess_mode == 'safe':
                print('No guaranteed safe moves remain. Stopping without guessing.'); return
            print('No forced safe moves. Calculating exact mine probabilities...',flush=True)
            target,risk=choose_guess(b,total)
            r,c=target
            if risk == 0:
                raise Stop('Probability and safe solver disagree; no click made')
            print(f'Lowest-risk guess: row {r+1}, column {c+1}; mine risk {float(risk):.2%}, survival {1-float(risk):.2%}.',flush=True)
            guess_board=b.copy()
            check_focus()
            if guess_mode == 'assisted':
                pg.moveTo(round(x0+xs[c]),round(y0+ys[r]),duration=.15)
                # Show a non-modal Windows message via the console only; game stays focused.
                print('Cursor is on the proposed tile. F7 approves ONE risky click; F9 stops. Do not click manually.',flush=True)
                try:
                    import winsound
                    winsound.Beep(850,180)
                except Exception: pass
                while key(F7): check_focus(); time.sleep(.03)
                while not key(F7): check_focus(); time.sleep(.03)
                while key(F7): check_focus(); time.sleep(.03)
            if not np.array_equal(guess_board,stable()): raise Stop('Board changed during guess calculation/approval; restart')
            moves=[target]
        else:
            moves=sorted(safe)
            print(f'{len(safe)} safe moves, {len(mines)} proven mines; {opened} clicks so far.',flush=True)
        for r,c in moves:
            pause_check(); check_focus(); cur=scan(); monotonic(b,cur); b=cur
            if guess_board is not None and not np.array_equal(guess_board,b): raise Stop('Board changed before risky click; restart')
            if b[r,c]>=0: continue # cascade: NEVER click an open number
            if b[r,c]!=HIDDEN: raise Stop('Target is flagged or changed')
            x=round(x0+xs[c]); y=round(y0+ys[r])
            pg.moveTo(x,y,duration=.04)
            pause_check(); check_focus()
            before=scan(); monotonic(b,before); b=before
            if guess_board is not None and not np.array_equal(guess_board,b): raise Stop('Board changed before risky click; restart')
            if b[r,c]>=0: continue
            if b[r,c]!=HIDDEN or tuple(pg.position())!=(x,y): raise Stop('Target or mouse moved')
            check_focus(); pg.click(button='left'); opened+=1
            if guess_board is not None:
                guesses+=1
                print(f'Risky clicks made: {guesses}',flush=True)
            # Wait for the server to acknowledge this click before issuing another.
            deadline=time.monotonic()+8
            while True:
                time.sleep(.20); pause_check(); check_focus()
                new=scan(); monotonic(b,new)
                if new[r,c]>=0: b=new; break
                if time.monotonic()>=deadline: raise Stop('Server did not reveal target; stopping rather than double-clicking')

def self_test():
    # On this three-cell board the left tile must be a mine and the right tile safe.
    board=np.array([[HIDDEN,1,HIDDEN],[1,1,0]], dtype=np.int8)
    safe,mines=solve(board,1)
    if safe!={(0,2)} or mines!={(0,0)}:
        raise Stop(f"Self-test failed: {safe}, {mines}")
    from fractions import Fraction
    b=np.array([[HIDDEN,1,HIDDEN]],dtype=np.int8)
    assert probabilities(b,1)=={(0,0):Fraction(1,2),(0,2):Fraction(1,2)}
    # Two constrained cells share one mine; two outside cells share the other.
    b=np.array([[HIDDEN,1,HIDDEN,HIDDEN,HIDDEN]],dtype=np.int8)
    assert all(v==Fraction(1,2) for v in probabilities(b,2).values())
    # No constraints: all hidden cells have equal risk; flags are not trusted.
    b=np.array([[FLAG,HIDDEN,HIDDEN]],dtype=np.int8)
    assert all(v==Fraction(1,3) for v in probabilities(b,1).values())
    assert choose_guess(b,1)[0] != (0,0)
    print("PASS: dependencies loaded; safe solver and exact probability tests work.", flush=True)


if __name__ == '__main__':
    try:
        if '--self-test' in sys.argv:
            self_test()
        else:
            main()
    except (Stop, KeyboardInterrupt) as exc:
        print(f'\nStopped: {exc}', flush=True)
        sys.exit(1)
    except Exception:
        traceback.print_exc()
        sys.exit(1)
