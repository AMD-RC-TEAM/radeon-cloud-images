import ctypes as c
import os
from pathlib import Path
import torch
from sglang.srt.layers.logits_processor import LogitsProcessorOutput


class RadeonQwen4GGUF(torch.nn.Module):
    def __init__(self, config, **kwargs):
        super().__init__()
        self.lib = c.CDLL(str(Path(__file__).resolve().parents[1] / "librcq4.so"))
        self.lib.start_q4.argtypes = [c.c_char_p] + [c.c_int]*4
        self.lib.step_q4.argtypes = [c.c_int]*2 + [c.c_void_p]*4
        self.slots = int(os.environ["RC_SEQS"])
        self.async_copy = os.getenv("RC_ASYNC", "0") == "1"
        self.cursor = 0
        self.events = [None, None]
        if self.async_copy:
            self.staging = torch.empty((2,self.slots,config.vocab_size),
                                       dtype=torch.float32, device="cpu",pin_memory=True)
        # Chunked prefill keeps its pool slot. Free recurrent state and KV
        # immediately on completion, abort or retraction, even for idle slots.
        from sglang.srt.mem_cache.memory_pool import ReqToTokenPool
        original = ReqToTokenPool.free
        lib = self.lib
        def release(pool, req):
            if lib.release_q4(req.req_pool_idx - 1):
                raise RuntimeError("Unable to free GGUF slot")
            return original(pool, req)
        ReqToTokenPool.free = release
        self.vocab = self.lib.start_q4(os.fsencode(os.environ["RC_GGUF"]),
            int(os.environ["RC_CTX"]), self.slots, int(os.environ["RC_CHUNK"]),
            int(os.environ.get("RC_LAYERS","99")))
        if self.vocab != config.vocab_size:
            raise RuntimeError(f"GGUF initialization/vocab mismatch: {self.vocab} vs {config.vocab_size}")

    def load_weights(self, weights):
        # The GGUF shards are loaded in start_q4, not through HF's tensor loader.
        pass

    @torch.no_grad()
    def forward(self, input_ids, positions, forward_batch, **kwargs):
        req = forward_batch.req_pool_indices.tolist()
        lengths = ([1]*len(req) if forward_batch.forward_mode.is_decode()
                   else forward_batch.extend_seq_lens.tolist())
        if sum(lengths) != input_ids.numel() or len(set(req)) != len(req):
            raise RuntimeError("Invalid packed batch")
        seq = torch.tensor([s-1 for s,k in zip(req,lengths) for _ in range(k)],
                           dtype=torch.int32,device="cpu")
        ids = input_ids.to(device="cpu",dtype=torch.int32).contiguous()
        pos = positions.to(device="cpu",dtype=torch.int32).contiguous()
        if self.async_copy:
            idx = self.cursor
            self.cursor ^= 1
            if self.events[idx] is not None:
                self.events[idx].synchronize()
            out = self.staging[idx,:len(req)]
        else:
            out = torch.empty((len(req),self.vocab),dtype=torch.float32,device="cpu")
        rc = self.lib.step_q4(ids.numel(),len(req),ids.data_ptr(),pos.data_ptr(),
                              seq.data_ptr(),out.data_ptr())
        if rc:
            raise RuntimeError(f"GGUF decode rc={rc} req={req} lengths={lengths} positions={pos[:4]}")
        logits = out.to(input_ids.device,non_blocking=self.async_copy)
        if self.async_copy:
            self.events[idx] = torch.cuda.current_stream().record_event()
        return LogitsProcessorOutput(next_token_logits=logits)


EntryClass = RadeonQwen4GGUF
