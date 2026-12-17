"""Local evidence scoring adapter for SAG-Wiki's SystemOne HTTP interface.

No embeddings are generated, retained or indexed. Scores combine pairwise MiniLM
relevance and literal evidence signals. This is not the vendor's Jev model.
"""
import json, math, os, re, threading, time
from pathlib import Path
from functools import lru_cache
from fastapi import FastAPI, HTTPException
import numpy as np
from tokenizers import Tokenizer
import onnxruntime as ort

MODEL=Path(os.getenv("EDONE_MODELS","/opt/edone/models"))
options=ort.SessionOptions()
options.intra_op_num_threads=3
options.inter_op_num_threads=1
options.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_ALL
options.add_session_config_entry('session.intra_op.allow_spinning','0')
engine=ort.InferenceSession(str(MODEL/"model.onnx"),options,providers=["CPUExecutionProvider"])
tk=Tokenizer.from_file(str(MODEL/"tokenizer.json"))
tk.enable_truncation(max_length=208)
tk.enable_padding(pad_id=tk.token_to_id("<pad>") or 1,pad_token="<pad>")
lock=threading.Lock()
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
stats={"batches":0,"scored":0}
@app.get('/healthz')
def health():return {"ok":True,"model":"mmarco-mMiniLMv2-L12-H384-v1-int8","device":"cpu",**stats}

def words(s):
    items=set()
    for run in re.findall('[a-z0-9]+|[一-龥]+',s.lower()):
        if re.match('[a-z0-9]',run) or len(run)<3:items.add(run)
        else:items.update(run[i:i+2] for i in range(len(run)-1))
    return items-{'是什么','如何','需要','时候','什么时候','多少','哪里','什么','时间','哪些','了解','请问','有关'}
def coverage(tokens,text):
    text=text.lower()
    return sum(1 for word in tokens if word in text)/max(1,len(tokens))
def window(q,c,tokens):
    t=str(c.get('candidate_title',''))[:110]
    head=str(c.get('candidate_heading',''))[-100:]
    p=str(c.get("candidate_passage",""))[:14000]
    if len(p)>260:
        p=max((p[i:i+285] for i in range(0,len(p),180)),key=lambda x:coverage(tokens,x))
    return t+' '+head+' '+p
def infer(pairs):
    enc=tk.encode_batch(pairs)
    tensors={'input_ids':np.array([s.ids for s in enc],dtype=np.int64),
             'attention_mask':np.array([s.attention_mask for s in enc],dtype=np.int64)}
    return engine.run(None,tensors)[0].reshape(-1).tolist()

@app.post("/systemone")
@app.post("/v1/systemone")
def decide(req:dict):
    try:
        state=req["state"];state=json.loads(state) if isinstance(state,str) else state
        q=state['original_question'][:400]
        questions=req["questions"]
        if not q or not isinstance(questions,dict) or not 1<=len(questions)<=512:raise ValueError()
        prev=' '.join(str(v.get('title','')) for v in state.get('previously_retrieved_evidence',[])[:10])
        terms=words(q); context=words(prev)-terms
        passages=[window(q,c["instructions"],terms) for c in questions.values()]
    except (KeyError,TypeError,ValueError,AttributeError):raise HTTPException(422,'unsupported decision request')
    results=[]
    with lock:
        for pos in range(0,len(passages),8):
            batch=passages[pos:pos+8]
            scores=infer([(q,x) for x in batch])
            for score,txt in zip(scores,batch):
                raw=1/(1+math.exp(-max(-30,min(30,float(score)/2))))
                lexical=coverage(terms,txt)
                support=min(1,coverage(context,txt)*4) if context else 0
                value=0.60*raw+0.36*lexical+0.04*support
                if q.lower() in txt.lower():value=max(.89,value)
                results.append(min(.998,max(.001,round(value,5))))
        stats['scored']+=len(results);stats['batches']+=1
    return {"answers":{k:{"type":"noul","noul":v} for k,v in zip(questions,results)}}
