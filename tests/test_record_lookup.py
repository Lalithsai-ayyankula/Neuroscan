"""Record lookup checks using only an in-memory fixture."""
import json
import sqlite3
from uuid import uuid4


from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend.platform import conversations as api


def test_find_records(monkeypatch):
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.row_factory = lambda cur,row: dict(zip([col[0] for col in cur.description],row))
    db.executescript("""
        create table studies(id,org,patient,study_id,accession);
        create table patients(id,org,external_id);
        create table batch_items(id,study,job,state);
        create table batch_jobs(id,org,kind);
        create table audit_events(org,actor,action,target);
        create table reports(id,item,method,body);
        create table extraction_results(report,fields,missing);
        create table mri_images(id,item);
        create table mri_analyses(id,image,model,result);
        create table model_versions(id,digest);
        insert into patients values (1,'A','P1'),(2,'B','P1');
        insert into batch_jobs values (1,'A','mri'),(2,'A','reports'),(3,'B','mri');
    """)
    study,other,item,foreign = [str(uuid4()) for _ in range(4)]
    db.executemany("insert into studies values (?,?,?,?,?)",
                   [(study,'A',1,'S1','ACC'),(other,'B',2,'S1','ACC')])
    db.executemany("insert into batch_items values (?,?,?,?)",
                   [(item,study,1,'done'),(foreign,other,3,'done'),
                    ('x',study,3,'done'),('y',study,2,'failed'),('z',study,2,'done')])
    db.commit()

    class Session:
        def __enter__(self):
            return self

        def __exit__(self,*args):
            pass

        def execute(self,sql,args):
            return db.execute(sql.replace('%s','?'),tuple(str(a) if a is not None else None for a in args))

    monkeypatch.setattr(api,'connect',Session)
    app=FastAPI()
    app.include_router(api.router(lambda:dict(org='A', user_id='tester')))
    client=TestClient(app)
    root='/api/platform/intelligence'
    def query(kind,value):
        return client.post(root+'/lookup',json=dict(kind=kind,identifier=value))

    for kind,value in [('patient','P1'),('study','S1'),('accession','ACC'),('record',item)]:
        assert query(kind,value).json()==[dict(id=study,patient='P1',study='S1',accession='ACC',images=1,reports=1)]
    for value in ['%',"P1' OR 1=1 --",'p1']:
        assert query('patient',value).json()==[]
    assert query('record',foreign).json()==[]
    short='ABCDEF12'
    def add_record(suffix,study_id,job):
        rid=short.lower()+'-0000-4000-8000-00000000000'+suffix
        db.execute("insert into batch_items values (?,?,?,'done')",(rid,study_id,job))
        return rid
    add_record('1',other,3)
    assert query('record',short).json()==[]
    full=add_record('2',study,1)
    assert query('record',short).json()==query('record',full).json()
    assert query('record',short.lower()).json()[0]['id']==study
    single=add_record('3',None,1)
    db.execute("insert into mri_images values (1,?)",(single,))
    db.execute("insert into mri_analyses values (1,1,1,?)",(json.dumps(dict(
        predicted_class='Glioma',confidence=0.7,
        probabilities={'Glioma':0.7,'Meningioma':0.1,'No Tumor':0.1,'Pituitary':0.1})),))
    def decode(cur,row):
        data=dict(zip([col[0] for col in cur.description],row))
        if data.get('result'):
            data['result']=json.loads(data['result'])
        return data
    db.row_factory=decode
    result=query('record',single).json()[0]
    assert result['record']==single and result['kind']=='mri'
    assert result['sources'][0]['item']==single and result['sources'][0]['study'] is None
    assert 'Glioma' in result['sources'][0]['text']
    db.execute("update batch_items set study=null where id=?",(foreign,))
    assert query('record',foreign).json()==[]
    assert query('record',short).status_code==409
    assert query('record',full).json()[0]['id']==study
    db.execute("update batch_items set state='queued' where id=?",(single,))
    assert query('record',single).json()[0]['sources']==[]
    assert query('patient','  ').status_code==422
    assert query('record','invalid').status_code==422
    assert client.get(root+'/studies/'+other+'/evidence').status_code==404
    monkeypatch.setattr(api,'evidence',lambda c,org,s: [])
    assert client.get(root+'/studies/'+study+'/evidence').json()==[]
    db.row_factory = None
    assert db.execute("select count(*) from audit_events where action like '%P1%'").fetchone()[0]==0
    db.close()
