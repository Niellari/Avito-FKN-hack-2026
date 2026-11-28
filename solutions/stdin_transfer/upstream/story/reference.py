for _ in range(int(input())):
    n = int(input())
    words = [input() for i in range(n)]
    
    ans = 0
    for i in "abcde":
        counts = sorted([-len(word)+2*word.count(i) for word in words])[::-1]
        su, n = 0, 0
    
        for count in counts:
            su += count
            n += 1
            if su <= 0:
                n-=1
                break
    
        ans = max(ans, n)
    print(ans)