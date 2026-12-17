"""Public reusable typed DAG executor. No shell, networking, credentials, or model-written code."""
import argparse,base64,bz2,concurrent.futures,hashlib,json,lzma,pathlib,re,unittest,zlib
MAX=2*1024*1024
OPS={"ZLIB":("RAW","PACKED_ZLIB"),"BZ2":("RAW","PACKED_BZ2"),"LZMA":("RAW","PACKED_LZMA"),
     "UNZLIB":("PACKED_ZLIB","RAW"),"UNBZ2":("PACKED_BZ2","RAW"),"UNLZMA":("PACKED_LZMA","RAW"),
     "SHA256":("RAW","HASH")}
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def digest(b):return hashlib.sha256(b).hexdigest()
def require(ok,reason):
    if not ok:raise ValueError(reason)
def compile_graph(q):
    require(type(q) is dict and set(q)=={"schema","nodes","checks"} and q["schema"]=="PUBLIC_EXECUTOR_DAG_V1","SCHEMA")
    nodes=q["nodes"];checks=q["checks"]
    require(type(nodes) is list and 1<=len(nodes)<=24 and type(checks) is list and 1<=len(checks)<=8,"BOUND")
    types={"input":"RAW"};roots={"input":"input"};by={}
    for n in nodes:
        require(type(n) is dict and set(n)=={"id","op","src"},"NODE")
        k,op,src=n["id"],n["op"],n["src"]
        require(type(k) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,31}",k) is not None and k not in types,"ID")
        require(type(op) is str and op in OPS and type(src) is str and src in types,"OP_OR_DEPENDENCY")
        require(types[src]==OPS[op][0],"TYPE")
        types[k]=OPS[op][1];roots[k]=roots[src];by[k]=n
    checked=set()
    for c in checks:
        require(type(c) is dict and set(c)=={"actual","expected"},"CHECK")
        a,b=c["actual"],c["expected"]
        require(type(a) is str and a in by and b=="input" and types[a]=="RAW" and by[a]["op"].startswith("UN"),"CHECK_TYPE")
        require(a not in checked,"DUPLICATE_CHECK");checked.add(a)
    # Every compression must have a checked inverse, not merely an unchecked output.
    packed={k for k,t in types.items() if t.startswith("PACKED_")}
    require(packed and packed=={by[k]["src"] for k in checked},"UNCHECKED_COMPRESSION")
    require(all(n["id"] in checked or n["id"] in packed or n["op"]=="SHA256" for n in nodes),"UNVERIFIED_NODE")
    return by
def operation(op,b):
    require(type(b) is bytes and len(b)<=MAX,"INPUT_SIZE")
    if op=="ZLIB":r=zlib.compress(b,9)
    elif op=="BZ2":r=bz2.compress(b,9)
    elif op=="LZMA":r=lzma.compress(b,preset=3)
    elif op=="UNZLIB":
        d=zlib.decompressobj();r=d.decompress(b,MAX+1);require(d.eof and not d.unused_data and not d.unconsumed_tail,"STREAM")
    elif op=="UNBZ2":
        d=bz2.BZ2Decompressor();r=d.decompress(b,max_length=MAX+1);require(d.eof and not d.unused_data,"STREAM")
    elif op=="UNLZMA":
        d=lzma.LZMADecompressor(memlimit=64*1024*1024);r=d.decompress(b,max_length=MAX+1);require(d.eof and not d.unused_data,"STREAM")
    elif op=="SHA256":r=digest(b).encode("ascii")
    else:raise ValueError("OP")
    require(len(r)<=MAX,"OUTPUT_SIZE");return r
def execute(q,raw,workers=1):
    by=compile_graph(q);require(type(raw) is bytes and 0<len(raw)<=MAX//2,"RAW_BOUND")
    require(type(workers) is int and 1<=workers<=3,"WORKERS")
    values={"input":raw};pending=set(by);waves=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        while pending:
            ready=sorted(k for k in pending if by[k]["src"] in values)[:workers]
            require(bool(ready),"DEADLOCK")
            fs={k:pool.submit(operation,by[k]["op"],values[by[k]["src"]]) for k in ready}
            for k in ready:values[k]=fs[k].result();pending.remove(k)
            waves.append(ready)
    for c in q["checks"]:require(values[c["actual"]]==raw,"NONREGRESSION")
    return {"graph_sha256":digest(canon(q).encode()),"input_sha256":digest(raw),
            "outputs":{k:{"bytes":len(values[k]),"sha256":digest(values[k])} for k in sorted(by)},
            "checked":sorted(c["actual"] for c in q["checks"]),"waves":waves,
            "workers":workers,"product_certified":False}
def recipe(families):
    require(type(families) is list and 1<=len(families)<=3 and all(type(x) is str and x in ("ZLIB","BZ2","LZMA") for x in families) and len(set(families))==len(families),"FAMILIES")
    nodes=[];checks=[]
    for f in families:
        k=f.lower();nodes.extend([{"id":"pack_"+k,"op":f,"src":"input"},{"id":"restore_"+k,"op":"UN"+f,"src":"pack_"+k}])
        checks.append({"actual":"restore_"+k,"expected":"input"})
    nodes.append({"id":"source_hash","op":"SHA256","src":"input"})
    return {"schema":"PUBLIC_EXECUTOR_DAG_V1","nodes":nodes,"checks":checks}
def benchmark(raw):
    q=recipe(["ZLIB","BZ2","LZMA"])
    baseline=execute(q,raw,1);parallel=execute(q,raw,3)
    require(baseline["outputs"]==parallel["outputs"],"PARALLEL_REGRESSION")
    packed={k:v["bytes"] for k,v in baseline["outputs"].items() if k.startswith("pack_")}
    best=min(packed,key=lambda k:(packed[k],k));reference=packed["pack_zlib"]
    selected=best if packed[best]<reference else "pack_zlib"
    return {"schema":"PUBLIC_EXECUTOR_GRAPH_QA_V1","graph":q,"baseline":baseline,"parallel":parallel,
            "reference_bytes":reference,"selected":selected,"selected_bytes":packed[selected],
            "scope":"PUBLIC_ARTIFACT_ROUNDTRIP_ONLY","model_generated":False,"production_promoted":False,
            "private_inputs":False,"gpu_launched":False}
class Tests(unittest.TestCase):
    def test_roundtrip(self):
        q=recipe(["ZLIB","BZ2","LZMA"]);a=execute(q,b"public sample"*100,1);b=execute(q,b"public sample"*100,3);self.assertEqual(a["outputs"],b["outputs"])
    def test_untrusted_op(self):
        q=recipe(["ZLIB"]);q["nodes"][0]["op"]="SHELL";self.assertRaises(ValueError,compile_graph,q)
    def test_unchecked(self):
        q=recipe(["ZLIB","BZ2"]);q["checks"].pop();self.assertRaises(ValueError,compile_graph,q)
    def test_forward_reference(self):
        q=recipe(["ZLIB"]);q["nodes"].reverse();self.assertRaises(ValueError,compile_graph,q)
    def test_extra_field(self):
        q=recipe(["ZLIB"]);q["nodes"][0]["command"]="anything";self.assertRaises(ValueError,compile_graph,q)
    def test_repeated_id(self):
        q=recipe(["ZLIB"]);q["nodes"].append(q["nodes"][0]);self.assertRaises(ValueError,compile_graph,q)
    def test_capacity(self):self.assertRaises(ValueError,execute,recipe(["ZLIB"]),b"x",4)
    def test_bomb_bound(self):self.assertRaises(ValueError,operation,"UNZLIB",zlib.compress(b"x"*(MAX+1)))
    def test_no_promotion(self):self.assertFalse(benchmark(b"public"*100)["production_promoted"])
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--test",action="store_true");p.add_argument("--input");a=p.parse_args()
    if a.test:unittest.main(argv=[__file__],verbosity=2)
    else:
        raw=pathlib.Path(a.input).read_bytes()
        print("PUBLIC_EXECUTOR_GRAPH_QA",canon(benchmark(raw)),flush=True)
