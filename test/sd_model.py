import numpy as np
N=8
def step(u, E, mode):
    """u: list of N signed inputs (-128..127); E: list of N stored errors (prev cycle).
    returns y (N bits), new errors."""
    y=[0]*N; e=[0]*N
    for n in range(N):
        v = u[n] - E[n]
        if mode==1 and n>0:
            v += E[n-1] - e[n-1]
        y[n] = 1 if v >= 0 else 0
        e[n] = (128 if y[n] else -128) - v
    return y, e
def run(us, mode):
    """us: array T x N of signed inputs"""
    E=[0]*N; Y=[]; emax=0
    for u in us:
        y,E = step(list(u),E,mode); Y.append(y); emax=max(emax,max(abs(x) for x in E))
    return np.array(Y), emax
if __name__=='__main__':
    # DC stability sweep
    for mode in (0,1):
        worst=0; bad=[]
        for u in range(-128,128):
            Y,em=run(np.full((4000,N),u),mode); worst=max(worst,em)
            mean=(2*Y[1000:].mean(0)-1)*128
            if np.max(np.abs(mean-u))>1.0: bad.append(u)
        print('mode',mode,'max|e|',worst,'inputs with wrong mean:',bad[:5],len(bad))
