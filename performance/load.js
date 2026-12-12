import http from 'k6/http';
import {check,sleep} from 'k6';
export const options={stages:[{duration:'5s',target:5},{duration:'10s',target:10},{duration:'5s',target:0}],thresholds:{http_req_failed:['rate<0.01'],http_req_duration:['p(95)<1000'],checks:['rate>0.99']}};
export default function(){const r=http.get('http://localhost:8000/patients/1',{headers:{Authorization:'Bearer '+__ENV.QA_TOKEN}});check(r,{'status 200':r=>r.status===200,'patient correct':r=>r.json('id')===1});sleep(0.2);}
