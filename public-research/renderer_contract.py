"""Public model output contract, no network or credentials."""
import itertools,json,re
def grammar():
    # A strictly ascending subset ensures five distinct probes without post-hoc repair.
    # Model still chooses the subset, and generates its own hypotheses.
    lines=['root ::= "[" str "," str "," str "," "[" s0-0 "]]"','str ::= "\\"" [a-zA-Z0-9 ,.;:()_/-] [a-zA-Z0-9 ,.;:()_/-] [a-zA-Z0-9 ,.;:()_/-] [a-zA-Z0-9 ,.;:()_/-] [a-zA-Z0-9 ,.;:()_/-] [a-zA-Z0-9 ,.;:()_/-] [a-zA-Z0-9 ,.;:()_/-] [a-zA-Z0-9 ,.;:()_/-] [a-zA-Z0-9 ,.;:()_/-]{0,88} "\\""']
    for depth in range(5):
        for start in range(depth,5+depth):
            if depth==0 and start!=0:continue
            opts=[]
            for d in range(start,5+depth):
                opts.append('"'+str(d)+'"'+(' "," s'+str(depth+1)+'-'+str(d+1) if depth<4 else ''))
            lines.append('s'+str(depth)+'-'+str(start)+' ::= '+' | '.join(opts))
    return '\n'.join(lines)
def validate(content,stopped=False):
    if stopped:raise ValueError('TRUNCATED')
    try:a=json.loads(content)
    except (TypeError,ValueError):raise ValueError('INVALID_JSON')
    if type(a) is not list or len(a)!=4:raise ValueError('ENVELOPE')
    for i,x in enumerate(a[:3]):
        if type(x) is not str or not re.fullmatch(r'[a-zA-Z0-9 ,.;:()_/-]{8,96}',x) or len(x.strip())<8:raise ValueError('TEXT_'+str(i))
    if a[0].strip().lower()==a[1].strip().lower():raise ValueError('IDENTICAL_HYPOTHESES')
    ids=a[3]
    if type(ids) is not list or len(ids)!=5:raise ValueError('PROBE_COUNT')
    if any(type(x) is not int or not 0<=x<=8 for x in ids):raise ValueError('PROBE_RANGE')
    if sorted(set(ids))!=ids:raise ValueError('PROBE_ORDER_OR_DUPLICATE')
    return a
def selftest():
    g=grammar();rules=dict(line.split(' ::= ',1) for line in g.splitlines())
    def expand(depth,start):
        result=[]
        for option in rules['s'+str(depth)+'-'+str(start)].split(' | '):
            m=re.fullmatch(r'"([0-8])"(?: "," s([0-4])-([0-9]))?',option)
            assert m
            d=int(m[1])
            if depth==4:assert m[2] is None;result.append((d,))
            else:
                assert int(m[2])==depth+1 and int(m[3])==d+1
                result.extend((d,)+tail for tail in expand(depth+1,d+1))
        return result
    combos=expand(0,0)
    assert combos==list(itertools.combinations(range(9),5))
    sample=['Fit horizontal shear','Compare affine residual','Reject heldout loss',[0,2,4,6,8]]
    for ids in combos:assert validate(json.dumps(sample[:3]+[list(ids)]))[3]==list(ids)
    bad=[None,[],sample[:3]+[[0,0,1,2,3]],sample[:3]+[[8,7,6,5,4]],sample[:3]+[[0,1,2,3,9]],sample[:3]+[[False,1,2,3,4]],['short']+sample[1:],['x'*97]+sample[1:],[sample[0],sample[0],*sample[2:]],sample[:3]+[[1,2,3,4]],['        ']+sample[1:]]
    for x in bad:
        try:validate(json.dumps(x))
        except ValueError:pass
        else:raise AssertionError('bad accepted')
    try:validate(json.dumps(sample),True)
    except ValueError:pass
    else:raise AssertionError('truncated accepted')
    print('PUBLIC_CONTRACT_SELFTEST',json.dumps({'validSubsets':len(combos),'rejected':len(bad)+1,'modelCalls':0,'scope':'PUBLIC_SYNTHETIC_CONTRACT_ONLY'}))
if __name__=='__main__':selftest()
