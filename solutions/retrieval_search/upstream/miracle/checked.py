for _ in range(int(input())):
    l,r=map(int,input().split())
    d=abs(l-r)
    if d<=1:
        print(d)
    else:
        print((r-1)//2)