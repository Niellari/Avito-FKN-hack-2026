t = int(input())
for _ in range(t):
	n=int(input())
	l=input()
	flag=0
	x=[str(i) for i in [25,35,75,55,32,52,72,22,33,77,27,57]]
	for i in '14689':
		if i in l:
			print(1)
			print(i)
			flag=1
			break
	if flag==0:
		print(2)
		for i in range(n-1):
			for j in range(i+1,n):
				if l[i]+l[j] in x:
					print(l[i]+l[j])
					flag=1
					break
			if flag==1:
				break
	else:
		continue