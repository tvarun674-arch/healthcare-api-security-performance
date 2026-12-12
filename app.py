import os,time,threading
from collections import defaultdict,deque
from contextlib import asynccontextmanager
import jwt,psycopg
from fastapi import FastAPI,HTTPException,Depends,Header,Request
from fastapi.responses import Response,JSONResponse
from pydantic import BaseModel,Field
from prometheus_client import Counter,Histogram,generate_latest,CONTENT_TYPE_LATEST
DSN=os.getenv("DATABASE_URL","postgresql://qa:qa@localhost:5432/health")
SECRET=os.environ["JWT_SECRET"]
if len(SECRET)<32: raise RuntimeError("JWT_SECRET must have at least 32 characters")
@asynccontextmanager
async def lifespan(app):
    with psycopg.connect(DSN) as c:
        c.execute("create table if not exists patients(id int primary key,name text not null)")
        c.execute("insert into patients select i,'Synthetic Patient '||i from generate_series(1,40) i on conflict do nothing")
        c.execute("create table if not exists appointments(id bigint generated always as identity primary key,patient_id int references patients(id),slot text not null,unique(patient_id,slot))")
    yield
app=FastAPI(lifespan=lifespan)
COUNT=Counter("healthcare_requests_total","HTTP requests",["status"])
LAT=Histogram("healthcare_request_seconds","Request latency")
limits=defaultdict(deque)
lock=threading.Lock()
@app.middleware("http")
async def metrics(request:Request,call_next):
    start=time.monotonic()
    response=await call_next(request)
    COUNT.labels(str(response.status_code)).inc()
    LAT.observe(time.monotonic()-start)
    return response
def auth(authorization:str=Header(default="")):
    try:
        scheme,token=authorization.split(" ",1)
        if scheme.lower()!="bearer": raise ValueError()
        p=jwt.decode(token,SECRET,algorithms=["HS256"],issuer="health-qa",audience="health-api",options={"require":["exp","sub","role"]})
        if p["role"] not in ("doctor","patient","admin"): raise ValueError()
        if p["role"]=="patient" and (not p["sub"].isdigit() or not 1<=int(p["sub"])<=40): raise ValueError()
        return p
    except (jwt.PyJWTError,ValueError,AttributeError,TypeError): raise HTTPException(401,"Invalid token")
def access(p,id):
    if p["role"]=="patient" and p["sub"]!=str(id): raise HTTPException(403,"Forbidden")
@app.get("/health")
def health(): return {"status":"ok"}
@app.get("/metrics")
def metrics_endpoint(): return Response(generate_latest(),media_type=CONTENT_TYPE_LATEST)
@app.get("/patients/{id}")
def patient(id:int,p=Depends(auth)):
    access(p,id)
    with psycopg.connect(DSN) as c:
        row=c.execute("select id,name from patients where id=%s",(id,)).fetchone()
    if not row: raise HTTPException(404,"Not found")
    return {"id":row[0],"name":row[1]}
class Appointment(BaseModel):
    patient_id:int=Field(ge=1,le=40)
    slot:str=Field(min_length=1,max_length=80)
@app.post("/appointments",status_code=201)
def appointment(a:Appointment,p=Depends(auth)):
    access(p,a.patient_id)
    if p["role"]=="admin": raise HTTPException(403,"Forbidden")
    try:
        with psycopg.connect(DSN) as c:
            row=c.execute("insert into appointments(patient_id,slot) values(%s,%s) returning id",(a.patient_id,a.slot)).fetchone()
    except psycopg.errors.UniqueViolation: raise HTTPException(409,"Duplicate appointment")
    return {"id":row[0],"patient_id":a.patient_id}
@app.get("/limited")
def limited(p=Depends(auth)):
    now=time.monotonic()
    with lock:
        q=limits[(p["role"],p["sub"])]
        while q and now-q[0]>=60:q.popleft()
        if len(q)>=5: raise HTTPException(429,"Rate limit exceeded")
        q.append(now)
    return {"status":"ok"}

@app.get("/demo/patients/{id}")
def demo_patient(id:int,response:Response):
    response.headers["Access-Control-Allow-Origin"]="https://varun-virtusa-qa-portfolio.vercel.app"
    response.headers["Vary"]="Origin"
    response.headers["Cache-Control"]="no-store"
    if id < 1 or id > 40: raise HTTPException(404,"Not found")
    with psycopg.connect(DSN) as c:
        row=c.execute("select id,name from patients where id=%s",(id,)).fetchone()
    if not row: raise HTTPException(404,"Not found")
    return {"id":row[0],"name":row[1]}
