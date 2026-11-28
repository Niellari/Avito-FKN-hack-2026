for s in [*open(0)][2::2]:
	l=[*map(int,s.split())]
	a=min(l)
	print(min([a&x for x in l]))