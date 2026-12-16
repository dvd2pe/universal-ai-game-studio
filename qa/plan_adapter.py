"""Aggregate-only product planning interface, not a model launcher."""
import json
from glm_plan_gate import request,validate
def prepare(ledger):
    req=request(ledger)
    if req["mode"]=="HOLD":return {"status":"HOLD","request":req,"prompt":None}
    prompt=("Select one runnable CVP action from the provided choices. "
            "Return only JSON keys ledger_digest, action, variant. "
            "Never propose a different action, command, status, or certification. "
            "Preserve the exact ledger_digest. "+json.dumps({"ledger_digest":req["ledger_digest"],"choices":req["choices"]},separators=(",",":")))
    if len(prompt)>4000:raise ValueError("PROMPT_LIMIT")
    return {"status":"READY_FOR_AUTHORIZED_MODEL","request":req,"prompt":prompt}
def accept(ledger,model_receipt,verified_identity):
    # Caller must authenticate transport and receipt; never use identity emitted inside a candidate.
    if model_receipt.get("finish_reason")!="stop":raise ValueError("INCOMPLETE_RESPONSE")
    return validate(ledger,model_receipt["content"],verified_identity)
