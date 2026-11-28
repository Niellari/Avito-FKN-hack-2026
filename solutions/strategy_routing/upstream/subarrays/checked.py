for t in range(int(input())):
    n, k = map(int, input().split())
    *a, = map(int, input().split())
    print("YNeos"[1+sum(map(lambda i:a[i] < a[i-1], range(1, n))) > k::2])
