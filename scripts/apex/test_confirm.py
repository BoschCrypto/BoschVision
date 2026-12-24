"""Does the proposed rule actually catch the Dec 5-6 phantom wicks?

Engine feed = the sim's own Alpaca bars. Reference = Coinbase.
A synthetic short with its stop placed inside the phantom wick: the rule must
defer the fill, and must still execute when the move is real.
"""
import json, csv
import sys
sys.path.insert(0,"/home/user/BoschVision/scripts/apex")
from simport import run, ms, iso

ALP="/root/.claude/projects/-home-user-BoschVision/559afb0d-07df-51ed-8406-ebaf94ed0db2/tool-results/mcp-Lovable-query_database-inihrkbkezsh.txt"
CB="/tmp/claude-0/s/869039943553/scratchpad/review/bars"
raw=open(ALP).read(); raw=raw[raw.index("{"):raw.rindex("}")+1]
alp={}
for r in json.loads(raw)["rows"]:
    d={}
    for rec in r["bars"].split(";"):
        p=rec.split(","); d[int(p[0])]=(float(p[1]),float(p[2]),float(p[3]))
    alp[r["asset"]]=d
cb={}
for a in ("BTC","ETH"):
    d={}
    for row in csv.reader(open(f"{CB}/{a}_1h.csv")): d[int(row[0])]=(float(row[2]),float(row[3]),float(row[4]))
    cb[a]=d

print("The worst divergent hours on Dec 5-6 (engine vs reference):")
hits=[]
for a in ("BTC","ETH"):
    for t in sorted(set(alp[a])&set(cb[a])):
        if not (ms("2026-12-05T00:00:00Z")//1000 <= t < ms("2026-12-07T00:00:00Z")//1000): continue
        ah,al,ac=alp[a][t]; ch,cl,cc=cb[a][t]
        g=max(abs(ah/ch-1), abs(al/cl-1))
        if g>0.02: hits.append((a,t,ah,al,ac,ch,cl,cc,g))
for a,t,ah,al,ac,ch,cl,cc,g in sorted(hits,key=lambda x:-x[8])[:6]:
    print(f"  {a} {iso(t*1000)}  engine H{ah:,.2f} L{al:,.2f} C{ac:,.2f}"
          f" | ref H{ch:,.2f} L{cl:,.2f} C{cc:,.2f}  gap {g*100:.2f}%")

# synthetic test: short with the stop inside the phantom high
a,t,ah,al,ac,ch,cl,cc,g = max(hits,key=lambda x:x[8])
stop = (ah+ch)/2          # above the reference high, below the engine high
print(f"\nSynthetic SHORT on {a}, stop {stop:,.2f}")
print(f"  engine high {ah:,.2f} -> goes through  |  reference high {ch:,.2f} -> does not")
print(f"  engine close {ac:,.2f} -> {'beyond' if ac>=stop else 'NOT beyond'} the stop")

def decide(side, stop, bar, ref, defer, max_defer=1):
    h_,l_,c_ = bar; rh,rl,rc = ref
    hit = (side==1 and l_<=stop) or (side==-1 and h_>=stop)
    if not hit: return "no hit", 0
    ref_hit = (side==1 and rl<=stop) or (side==-1 and rh>=stop)
    close_through = (side==1 and c_<=stop) or (side==-1 and c_>=stop)
    if not ref_hit and not close_through and defer<max_defer: return "DEFERRED", defer+1
    return "EXECUTE", 0

r,d = decide(-1, stop, alp[a][t], cb[a][t], 0)
print(f"  -> rule says: {r}   (today's engine would have: EXECUTE)")

nxt = t+3600
if nxt in alp[a] and nxt in cb[a]:
    r2,_ = decide(-1, stop, alp[a][nxt], cb[a][nxt], d)
    print(f"  next hour {iso(nxt*1000)}: engine H{alp[a][nxt][0]:,.2f} ref H{cb[a][nxt][0]:,.2f} -> {r2}")

print("\nControl — a REAL move must still execute:")
real=None
for tt in sorted(set(alp[a])&set(cb[a])):
    ah2,al2,ac2=alp[a][tt]; ch2,cl2,cc2=cb[a][tt]
    s2=min(ah2,ch2)*0.999
    if ah2>=s2 and ch2>=s2 and abs(ah2/ch2-1)<0.002: real=(tt,s2); break
tt,s2=real
r3,_=decide(-1, s2, alp[a][tt], cb[a][tt], 0)
print(f"  {a} {iso(tt*1000)} stop {s2:,.2f}: engine H{alp[a][tt][0]:,.2f} ref H{cb[a][tt][0]:,.2f} -> {r3}")
