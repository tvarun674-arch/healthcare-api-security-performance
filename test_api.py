import os,time,uuid,jwt,pytest
from fastapi.testclient import TestClient
from app import app
def token(sub="doctor",role="doctor",**kw):
    p=dict(sub=sub,role=role,exp=int(time.time())+600,iss="health-qa",aud="health-api")
    p.update(kw)
    return jwt.encode(p,os.environ["JWT_SECRET"],algorithm="HS256")
def headers(*a,**kw):return {"Authorization":"Bearer "+token(*a,**kw)}
@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:yield c
@pytest.mark.parametrize("id",range(1,41))
def test_doctor(client,id):
    r=client.get(f"/patients/{id}",headers=headers())
    assert r.status_code==200 and r.json()=={"id":id,"name":f"Synthetic Patient {id}"}
@pytest.mark.parametrize("id",range(1,21))
def test_owner(client,id):
    assert client.get(f"/patients/{id}",headers=headers(str(id),"patient")).status_code==200
@pytest.mark.parametrize("id",range(2,22))
def test_cross_patient(client,id):
    assert client.get(f"/patients/{id}",headers=headers("1","patient")).status_code==403
@pytest.mark.parametrize("id",range(41,51))
def test_missing(client,id):
    assert client.get(f"/patients/{id}",headers=headers()).status_code==404
@pytest.mark.parametrize("claims",[{"exp":0},{"iss":"wrong"},{"aud":"wrong"},{"role":"unknown"},{"sub":"bad","role":"patient"},{"sub":"41","role":"patient"}])
def test_claims(client,claims):
    p=dict(sub="doctor",role="doctor",exp=int(time.time())+600,iss="health-qa",aud="health-api");p.update(claims)
    t=jwt.encode(p,os.environ["JWT_SECRET"],algorithm="HS256")
    assert client.get("/patients/1",headers={"Authorization":"Bearer "+t}).status_code==401
@pytest.mark.parametrize("value",["","Basic abc","Bearer invalid","Bearer a.b.c"])
def test_bad_auth(client,value):
    assert client.get("/patients/1",headers={"Authorization":value}).status_code==401
def test_wrong_signature(client):
    t=jwt.encode(dict(sub="doctor",role="doctor",exp=int(time.time())+600,iss="health-qa",aud="health-api"),"x"*32,algorithm="HS256")
    assert client.get("/patients/1",headers={"Authorization":"Bearer "+t}).status_code==401
def test_appointment(client):
    data={"patient_id":1,"slot":str(uuid.uuid4())}
    assert client.post("/appointments",json=data,headers=headers("1","patient")).status_code==201
    assert client.post("/appointments",json=data,headers=headers("1","patient")).status_code==409
    assert client.post("/appointments",json=data,headers=headers("2","patient")).status_code==403
    assert client.post("/appointments",json=data,headers=headers("admin","admin")).status_code==403
@pytest.mark.parametrize("data",[{"patient_id":0,"slot":"x"},{"patient_id":41,"slot":"x"},{"patient_id":1,"slot":""},{"patient_id":1,"slot":"x"*81}])
def test_validation(client,data):
    assert client.post("/appointments",json=data,headers=headers()).status_code==422
def test_limit(client):
    h=headers(str(uuid.uuid4()))
    assert [client.get("/limited",headers=h).status_code for _ in range(6)]==[200]*5+[429]
def test_metrics(client):
    assert "healthcare_requests_total" in client.get("/metrics").text
