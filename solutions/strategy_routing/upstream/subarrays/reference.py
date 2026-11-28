for _ in range(int(input())):
    n, k = map(int, input().split())
    a = list(map(int, input().split()))
    b=sorted([a[i], i] for i in range(n)); c=0
    for i in range(1,n):
        if b[i][1]!=b[i-1][1]+1:c+=1
    print('Yes' if c<k else 'No')
