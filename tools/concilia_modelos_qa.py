"""Offline discovery only. Never writes accounting rules."""
import argparse,json,csv
from pathlib import Path
from datetime import date

def train(rows,features,target):
    import numpy as np
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.linear_model import Ridge,Lasso,ElasticNet
    from sklearn.neural_network import MLPRegressor
    from sklearn.metrics import mean_absolute_error
    if not features or target in features or len(set(features))!=len(features):raise ValueError('Invalid features')
    rows=sorted(rows,key=lambda r:date.fromisoformat(r['fecha']))
    if any(r.get('certificado')!='true' for r in rows):raise ValueError('Certified labels required')
    days=sorted({r['fecha'] for r in rows})
    if len(days)<30:raise ValueError('At least 30 distinct certified dates required for exploratory training')
    cut=days[int(len(days)*.8)]; a=[r for r in rows if r['fecha']<cut];b=[r for r in rows if r['fecha']>=cut]
    def xy(rs):return np.array([[float(r[k]) for k in features] for r in rs]),np.array([float(r[target]) for r in rs])
    x,y=xy(a);u,v=xy(b)
    if not all(np.isfinite(q).all() for q in (x,y,u,v)):raise ValueError('Nonfinite data')
    models={'ridge':Ridge(),'lasso':Lasso(max_iter=10000),'elastic_net':ElasticNet(max_iter=10000),'mlp':MLPRegressor(hidden_layer_sizes=(16,),random_state=42,max_iter=2000)}
    results={}
    for name,m in models.items():
        p=make_pipeline(StandardScaler(),m);p.fit(x,y);results[name]={'mae_holdout':float(mean_absolute_error(v,p.predict(u)))}
    # Search simple signed sums, restricted to one or two operands.
    from itertools import combinations,product
    candidates=[]
    for size in (1,2):
        for cols in combinations(range(len(features)),size):
            for signs in product((-1,1),repeat=size):
                err=float(mean_absolute_error(y,sum(x[:,i]*s for i,s in zip(cols,signs))))
                candidates.append((err,cols,signs))
    err,cols,signs=min(candidates);results['symbolic']={'terms':dict((features[i],s) for i,s in zip(cols,signs)),'mae_train':err,'mae_holdout':float(mean_absolute_error(v,sum(u[:,i]*s for i,s in zip(cols,signs))))}
    return {'certificado':False,'train_dates':len(days[:int(len(days)*.8)]),'holdout_start':cut,'models':results}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('csv');p.add_argument('--features',nargs='+',required=True);p.add_argument('--target',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    with open(a.csv,encoding='utf-8-sig',newline='') as f:r=train(list(csv.DictReader(f)),a.features,a.target)
    Path(a.out).write_text(json.dumps(r,indent=2),encoding='utf8')
