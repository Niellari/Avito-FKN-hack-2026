for dfs in range(int(input())):
    s=input().split('1')
    print(min(len([i for i in s if i!='']),2))