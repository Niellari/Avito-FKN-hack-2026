import sys
pin = sys.stdin.readline

for T in range(int(pin())):
    S = pin().strip()
    print((S[0] == '0')+('10' in S))