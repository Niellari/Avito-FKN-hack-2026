for s in[*open(0)][1:]:
	a,b,c=map(int,s.split())
	b,a=max(a,b),min(a,b)
	if b<2*a or c>2*(b-a):print(-1);continue
	n=2*(b-a)
	print((b-a+c-1)%n+1)