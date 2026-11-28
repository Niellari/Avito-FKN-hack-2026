for t in range(int(input())):
  k=int(input())
  s=input()
  s2=int(s)
  f=True
  lx=['4','6','8','9','1']
  l=['27', '35', '12', '22', '77', '15', '57', '55', '25','33']
  for i in lx:
    if(i in s):
      f=False
      print(1)
      print(i)
      break
  if(f):
    for i in l:
      xx1=s.find(i[0])
      if(xx1!=-1):
        if(i[1] in s[xx1+1:]):
          print(2)
          print(i)
          break