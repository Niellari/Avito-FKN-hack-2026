def solve():
    s=input()
    c = [0,0]
    kl = [5,5]
    for i in range(10):
        team = i&1
        if s[i] != '?':
            c[team] += ord(s[i]) - ord('0')
        else:
            bias = 0 if c[0] >= c[1] else 1
            if bias == team:
                c[team] += 1
        kl[team] -= 1

        if c[0] > c[1] + kl[1] or c[1] > c[0]+kl[0]:
            return i+1
    return 10

for _ in range(int(input())):
    print(solve())
