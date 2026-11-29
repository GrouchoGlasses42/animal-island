import sys
lines=open(sys.argv[1]).read().splitlines()
a,b=int(sys.argv[2],16),int(sys.argv[3],16)
for l in lines:
    try: addr=int(l.split(":")[0],16)
    except ValueError: continue
    if a<=addr<b: print(l[:72])
