for _ in range(int(input())):
  n=int(input())
  s=input()
  if len(set(s))==1:
    print(-1,-1)
  else:
    m=max(s.index("a"),s.index("b"))
    print(m,m+1)