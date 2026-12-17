import modal,hashlib,json,math,subprocess,tempfile,time,urllib.request
from pathlib import Path
from omega_problem_solver import validate_request,proposal,canonical,digest,MODEL,REV
app=modal.App("omega-bounded-solver-inference-v1")
model="ggml-org/GLM-5.3-Flash-GGUF"
rev="93ae818df1f051c6ae901ca798baf5e13be654b3"
volume=modal.Volume.from_name("cvp-glm53-flash-q2-cache",create_if_missing=False,environment_name="main")
image=(modal.Image.from_registry("nvidia/cuda:12.8.1-devel-ubuntu22.04",add_python="3.11")
 .apt_install("git","cmake","build-essential","libcurl4-openssl-dev")
 .pip_install("huggingface_hub==0.36.0")
 .run_commands("git init /opt/llama && cd /opt/llama && git remote add origin https://github.com/ggml-org/llama.cpp.git && git fetch --depth 1 origin 1579b02545274244eb159d204218d8dfab37baf0 && git checkout --detach FETCH_HEAD",
 "set -eu; test -r /usr/local/cuda/lib64/stubs/libcuda.so; mkdir -p /tmp/cvp-cuda-link; ln -sf /usr/local/cuda/lib64/stubs/libcuda.so /tmp/cvp-cuda-link/libcuda.so.1; printf '#include <cuda.h>\\nCUresult probe(CUmemGenericAllocationHandle h){return cuMemRelease(h);}\\n' > /tmp/cvp-cuda-link/probe.c; cc -shared -fPIC -I/usr/local/cuda/include /tmp/cvp-cuda-link/probe.c -L/usr/local/cuda/lib64/stubs -lcuda -o /tmp/cvp-cuda-link/libprobe.so; printf 'extern int probe(unsigned long long); int main(void){return probe(0);}\\n' > /tmp/cvp-cuda-link/main.c; cc /tmp/cvp-cuda-link/main.c -L/tmp/cvp-cuda-link -lprobe -Wl,-rpath-link,/tmp/cvp-cuda-link -o /tmp/cvp-cuda-link/probe; echo CVP_CUDA_LINK_PREFLIGHT_PASS",
 "cmake -S /opt/llama -B /opt/llama/build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=90 -DCMAKE_EXE_LINKER_FLAGS=-Wl,-rpath-link,/tmp/cvp-cuda-link -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_SERVER=ON -DCMAKE_BUILD_TYPE=Release",
 "cmake --build /opt/llama/build -j 8 --target llama-server && rm -rf /tmp/cvp-cuda-link && echo CVP_CUDA_SERVER_BUILD_PASS").add_local_python_source("omega_problem_solver"))
@app.function(image=image,gpu="H200",cpu=8,memory=131072,ephemeral_disk=524288,timeout=420,retries=0,min_containers=0,max_containers=1,scaledown_window=2,volumes={"/weights":volume.read_only()})
def decide(requests):
    if type(requests) is not list or not 1<=len(requests)<=8:raise ValueError("BATCH")
    for q in requests:validate_request(q)
    if len({q["slot"] for q in requests})!=len(requests):raise ValueError("SLOT_DUPLICATE")
    t=time.monotonic()
    gpu=subprocess.check_output(["nvidia-smi","--query-gpu=name","--format=csv,noheader"],text=True).strip();assert "H200" in gpu
    root=Path("/weights")/rev
    manifest=json.loads((root/"verified.json").read_text())
    expected={"GLM-5.3-Flash-Q2_K_S-00001-of-00002.gguf":(9430112,"22e3599ff1cac02e854269b610030800e319151e1ed01838d7087f20b187091d"),"GLM-5.3-Flash-Q2_K_S-00002-of-00002.gguf":(110017922752,"61ed849acb67dc7832eda82e9fad0f0257edcd20ced1fc7640e5e329ed6951b4")}
    assert manifest=={"repository":model,"revision":rev,"files":{k:{"size":size,"sha256":sha} for k,(size,sha) in expected.items()}}
    assert all((root/k).is_file() and not (root/k).is_symlink() and (root/k).stat().st_size==size for k,(size,_) in expected.items())
    with tempfile.TemporaryDirectory() as d:
        with open(Path(d)/"server.log","w") as log:
            p=subprocess.Popen(["/opt/llama/build/bin/llama-server","-m",str(root/next(iter(expected))),"-ngl","999","-c","4096","-np","1","-ub","256","--host","127.0.0.1","--port","8080","--jinja"],stdout=log,stderr=subprocess.STDOUT)
            try:
                while time.monotonic()-t<280:
                    assert p.poll() is None
                    try:
                        with urllib.request.urlopen("http://127.0.0.1:8080/health",timeout=2) as r:
                            if json.load(r).get("status")=="ok":break
                    except OSError:pass
                    time.sleep(2)
                else:raise TimeoutError("MODEL_NOT_READY")
                def infer(q):
                    grammar="root ::= "+json.dumps('{"method":')+" method "+json.dumps(',"diagnosis":')+" text "+json.dumps('}')+"\n"
                    grammar+="method ::= "+" | ".join(json.dumps(str(i)) for i in q["allowed"])+"\n"
                    grammar+=r'text ::= "\"" [a-zA-Z0-9 ,.;:()_/-]{8,100} "\""'
                    prompt="Diagnose a public synthetic checkpoint journal and choose a remaining method. Seek crash recovery, revision fencing, deduplication and restart. Explain the reason in one short sentence. No commands or executable code. Return only method and diagnosis JSON. "+canonical(q)+"\nJSON:"
                    req=urllib.request.Request("http://127.0.0.1:8080/completion",data=json.dumps({"prompt":prompt,"grammar":grammar,"n_predict":140,"temperature":0,"stream":False,"cache_prompt":False}).encode(),headers={"Content-Type":"application/json"})
                    with urllib.request.urlopen(req,timeout=45) as r:v=json.load(r)
                    if v.get("stopped_limit") or v.get("stop_type")=="limit":raise ValueError("OUTPUT_TRUNCATED")
                    return proposal(q,json.loads(v["content"]))
                rows=[]
                for q in requests:
                    rows.append({"slot":q["slot"],"requestDigest":digest(q),"proposal":infer(q)})
                return {"schema":"PUBLIC_SOLVER_MODEL_RECEIPT_V1","model":MODEL,"revision":REV,"gpu":"H200","scope":"PUBLIC_SYNTHETIC_CHECKPOINT_QA_ONLY","modelCalls":len(rows),"results":rows,"productionCertified":False,"seconds":round(time.monotonic()-t,3)}
            finally:
                p.terminate()
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait()
