import sys

input = sys.stdin.readline

n = int(input())
a = [*map(int, input().split())]
m = int(input())
mx = max(a)

for _ in range(m):
    x, y = map(int, input().split())
    
    d = (x+y)-sum(a)
    
    if d<0:
        d = 0
    
    e = 0
    if mx<x:
        e = x-mx
    
    ans = max(d, e)
    
    print(ans)