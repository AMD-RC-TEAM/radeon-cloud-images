"""TP=1 native SGLang text model for Qwen4-35B-A3B on Radeon."""
from types import SimpleNamespace
import os, glob
import gguf
import torch
import torch.nn.functional as F
from torch import nn
from sglang.srt.layers.logits_processor import LogitsProcessorOutput
from sglang.kernels.ops.attention.fla.chunk import chunk_gated_delta_rule
from sglang.kernels.ops.attention.fla.fused_recurrent import fused_recurrent_gated_delta_rule_packed_decode
import moe
from qsa import Attention
from ple import PLE

def dense(t):
    # bounded CPU scratch even for the 248k token vocabulary
    dtype=torch.float32 if t.name.endswith(('ffn_gate_inp.weight','ssm_a','ssm_dt.bias')) else torch.bfloat16
    out=torch.empty(tuple(map(int,t.shape[::-1])),device='cuda',dtype=dtype)
    for i in range(0,len(out),4096):
        a=gguf.quants.dequantize(t.data[i:i+4096],t.tensor_type)
        out[i:i+4096].copy_(torch.from_numpy(a))
    return out

def rms(x):
    y=x.float()
    return (y*torch.rsqrt(y.square().mean(-1,keepdim=True)+1e-6)).to(x.dtype)

def hc(x,w,name):
    h=rms(x.view(-1,4,2048)).flatten(1)*w[name+'_norm']
    a=F.linear(h,w[name+'_down_inject' if name!='output_hc' else name+'_down']) * 0.25
    mix=F.linear(F.silu(a[:,:256]),w[name+'_up']).sigmoid()
    return (h*mix).view(-1,4,2048).mean(1), 2*a[:,256:].sigmoid()

def inject(x,y,g):
    return torch.addcmul(x.view(-1,4,2048),y[:,None,:],g[:,:,None]).flatten(1)

class GDN(nn.Module):
    def __init__(self,w):
        super().__init__()
        self.w=w
        # GGUF stores V heads tiled by key. Restore SGLang's grouped order.
        p=torch.arange(32,device='cuda').view(2,16).T.flatten()
        v=(p[:,None]*128+torch.arange(128,device='cuda')).flatten()
        qk=torch.arange(4096,device='cuda')
        for k,index in [('attn_qkv_gate',torch.cat([qk,v+4096,v+8192])),
                        ('ssm_conv1d',torch.cat([qk,v+4096])),
                        ('ssm_beta_alpha',torch.cat([p,p+32]))]:
            w[k]=w[k][index]
        w['ssm_out']=w['ssm_out'][:,v].contiguous()
        self.A=w['ssm_a'][p].float()
        self.logA=(-self.A).log()
        self.dt=w['ssm_dt.bias'][p].float()
        self.hist=torch.zeros((34,3,8192),device='cuda',dtype=torch.bfloat16)
        self.state=torch.zeros((34,32,128,128),device='cuda',dtype=torch.float32)

    def forward(self,x,pos,b):
        w=self.w
        qkv,z=F.linear(x,w['attn_qkv_gate']).split((8192,4096),dim=1)
        beta,a=F.linear(x,w['ssm_beta_alpha']).chunk(2,dim=1)
        idx=b.req_pool_indices
        if b.reset.numel():
            self.state.index_fill_(0,b.reset,0.)
            self.hist.index_fill_(0,b.reset,0.)
        history=self.hist.index_select(0,idx)
        full=torch.cat([history.flatten(0,1),qkv])
        taps=w['ssm_conv1d']
        y=full[b.conv[:,0]]*taps[:,0]
        for i in range(1,4):
            y.addcmul_(full[b.conv[:,i]],taps[:,i])
        self.hist.index_copy_(0,idx,full[b.tail])
        y=F.silu(y)
        if b.decode:
            out=y.new_empty(len(x),1,32,128)
            fused_recurrent_gated_delta_rule_packed_decode(y,a,beta,self.logA,self.dt,128**-.5,self.state,out,idx,True)
        else:
            q,k,v=[u.view(1,len(x),-1,128) for u in y.split([2048,2048,4096],1)]
            g=self.A*F.softplus(a.float()+self.dt)
            out=chunk_gated_delta_rule(q.contiguous(),k.contiguous(),v.contiguous(),g[None],beta.sigmoid()[None],
                initial_state=self.state,initial_state_indices=idx,cu_seqlens=b.cu,use_qk_l2norm_in_kernel=True)[0]
        val=rms(out.view(-1,128))*w['ssm_norm']
        return F.linear(val.view(-1,4096)*z.sigmoid(),w['ssm_out'])

class Decoder(nn.Module):
    def __init__(self,i,tensors,table,fields):
        super().__init__()
        w=self.w={k:dense(t) for k,t in tensors.items() if not k.endswith('_exps')}
        self.ple=PLE(w,table,fields) if i==1 else None
        if i%4==3:
            self.attn=Attention(w)
            self.attn.layer_idx=i//4
        else:
            self.attn=GDN(w)
        self.weights=moe.prepare(*(tensors['ffn_'+k+'_exps'] for k in ('gate','up','down')))
        w['shared']=torch.cat([w.pop('ffn_gate_shexp'),w.pop('ffn_up_shexp')])

    def forward(self,x,ids,pos,b):
        w=self.w
        if self.ple is not None:
            x=x+self.ple(x,ids,b)
        h,g=hc(x,w,'hc_attn')
        x=inject(x,self.attn(h,pos,b),g)
        h,g=hc(x,w,'hc_ffn')
        scores,ids8=F.linear(h.float(),w['ffn_gate_inp']).topk(8)
        y=moe.routed(h,self.weights,ids8,scores.softmax(-1))
        gate,up=F.linear(h,w['shared']).chunk(2,-1)
        shared=F.linear(F.silu(gate)*up,w['ffn_down_shexp'])
        y=y+shared*F.linear(h,w['ffn_gate_inp_shexp'][None]).sigmoid()
        return inject(x,y,g)

class Qwen4NativeForCausalLM(nn.Module):
    def __init__(self,config,**kwargs):
        super().__init__()
        paths=sorted(glob.glob(os.environ['RC_DATA']+'/gguf/UD-Q4_K_M/*.gguf'))
        assert len(paths)==2
        readers=[gguf.GGUFReader(p) for p in paths]
        ts={t.name.removesuffix('.weight'):t for r in readers for t in r.tensors}
        self.w={k:dense(ts[k]) for k in ('token_embd','output','output_hc_down','output_hc_up','output_hc_norm')}
        self.layers=nn.ModuleList()
        for i in range(40):
            prefix=f'blk.{i}.'
            self.layers.append(Decoder(i,{k[len(prefix):]:t for k,t in ts.items() if k.startswith(prefix)},ts['per_layer_token_embd'],readers[0].fields))
            if i%5==4: print('native loaded',i+1,torch.cuda.memory_allocated()/2**30,flush=True)
        self.logged=set()

    def load_weights(self,weights):
        # GGUF parameters already loaded directly into native packed tensors
        pass

    @torch.no_grad()
    def forward(self,input_ids,positions,forward_batch,**kwargs):
        from sglang.srt.model_executor.forward_context import get_attn_backend
        backend=get_attn_backend()
        f=forward_batch
        slots=f.req_pool_indices.tolist()
        decode=f.forward_mode.is_decode()
        lens=[1]*len(slots) if decode else f.extend_seq_lens.tolist()
        starts=[e-n for e,n in zip(f.seq_lens.tolist(),lens)]
        b=SimpleNamespace(slots=slots,decode=decode,lens=lens,starts=starts,req_pool_indices=f.req_pool_indices,
             req_to_token_pool=backend.req_to_token_pool,token_to_kv_pool=backend.token_to_kv_pool,out_cache_loc=f.out_cache_loc)
        cu=[0]; conv=[]; tail=[]
        for j,n in enumerate(lens):
            off=3*len(slots)+cu[-1]
            seq=[3*j,3*j+1,3*j+2]+list(range(off,off+n))
            conv.extend(seq[i:i+4] for i in range(n))
            tail.append(seq[-3:])
            cu.append(cu[-1]+n)
        assert cu[-1]==input_ids.numel() and max(slots)<34
        b.cu=torch.tensor(cu,device='cuda',dtype=torch.int32)
        b.conv=torch.tensor(conv,device='cuda',dtype=torch.long)
        b.tail=torch.tensor(tail,device='cuda',dtype=torch.long)
        b.reset=torch.tensor([i for i,n in zip(slots,starts) if n==0],device='cuda',dtype=torch.long)
        w=self.w
        x=w['token_embd'][input_ids].repeat(1,4)
        self.layers[1].ple.prefetch(input_ids,b)
        for layer in self.layers:
            x=layer(x,input_ids,positions,b)
        x,_=hc(x[b.cu[1:]-1],w,'output_hc')
        logits=F.linear(x,w['output']).float()
        if decode not in self.logged:
            assert torch.isfinite(logits).all()
            print('Qwen4NativeForCausalLM.forward',decode,len(self.layers),'layers, finite, top',logits.argmax(-1).tolist(),flush=True)
            self.logged.add(decode)
        return LogitsProcessorOutput(next_token_logits=logits)

EntryClass=Qwen4NativeForCausalLM
