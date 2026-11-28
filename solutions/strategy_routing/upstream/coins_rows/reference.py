for ii in range(int(input())):
	n=int(input())
	a = list(map(int, input().split()))
	b = list(map(int, input().split()))
	u,d,co=0,sum(a),10**9
	for jj in range(n):
		d-=a[jj]
		co=min(co,max(u,d))
		u+=b[jj]
	print(co)