for s in [*open(0)][2::2]:
	l=[*map(int,s.split())]
	a=min(l)
	for x in l:
		a=a&x
	print(a)