t=int(input())
nm=[]
for sljaslfkj in range(t):
	n=int(input())
	sl=[]
	for i in range(n):
		sl.append(input())
	l='abcde'
	maxn=0
	for i in l:
		s2=sorted(sl,key=lambda j:j.count(i)/len(j),reverse=True)
		coun=0
		tmp=''
		for j in s2:
			last=tmp
			tmp+=j
			if tmp.count(i)/len(tmp)>0.5:
				coun+=1
			else:
				tmp=last
		maxn=max(maxn,coun)
	print(maxn)
