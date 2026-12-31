"""Qwen4 text PLE for packed SGLang batches, including chunked prefill.

The 160 M-row IQ4_NL embedding stays mapped on the host. Only selected
quantized rows are transferred. The projection, gate and dilated convolution
run on the same device as the residual streams.
"""
import math

import numpy as np
import torch
import torch.nn.functional as F
from gguf.quants import IQ4_NL


class PLE(torch.nn.Module):
    def __init__(self, w, table, fields):
        super().__init__()
        if table.tensor_type.name != "IQ4_NL" or table.data.shape[1:] != (72,):
            raise ValueError("Expected 128-wide IQ4_NL per_layer_token_embd")
        self.rows = table.data

        def meta(k):
            return np.asarray(fields["qwen4exp.ple." + k].contents(), dtype=np.int64)

        self.mul = meta("layer_multipliers").reshape(3)
        self.offset = meta("head_offsets").reshape(2, 8)
        self.mod = meta("head_vocab_sizes").reshape(2, 8)
        self.eos = int(meta("eos_token_id").item())
        if (self.offset + self.mod).max() > len(self.rows):
            raise ValueError("PLE embedding table is truncated")
        self.key = w["ple_key"]
        self.value = w["ple_value"]
        self.filt = w["ple_conv1d"].reshape(8192, 4).T.float().contiguous()
        self.scales = {
            k: w["ple_norm_" + k].view(4, 2048).float() for k in ("key", "query", "conv")
        }
        dev = self.key.device
        self.levels = torch.tensor(IQ4_NL.kvalues, dtype=torch.float32, device=dev)
        self.token_history = np.full((128, 2), self.eos, dtype=np.int64)
        self.conv_history = self.key.new_zeros((128, 9, 8192))
        self.copy_stream = torch.cuda.Stream(device=dev) if dev.type == "cuda" else None
        self.pending = None

    def _lookup(self, ids, b):
        # Flattened request boundaries select cached predecessors instead
        # of letting the previous request's tokens enter the hash.
        slots = np.asarray(b.slots, dtype=np.int64)
        lens = np.asarray(b.lens, dtype=np.int64)
        reset = np.asarray(b.starts) == 0
        self.token_history[slots[reset]] = self.eos
        ids = ids.detach().cpu().numpy().astype(np.int64, copy=False).reshape(-1)
        last = np.cumsum(lens) - 1
        first = last + 1 - lens
        prev = np.roll(ids, 1)
        prev[first] = self.token_history[slots, 1]
        prev2 = np.roll(prev, 1)
        prev2[first] = self.token_history[slots, 0]
        prev2[prev == self.eos] = self.eos
        self.token_history[slots, 0] = prev[last]
        self.token_history[slots, 1] = ids[last]
        bi = ids * self.mul[0] ^ prev * self.mul[1]
        tri = bi ^ prev2 * self.mul[2]
        mix = np.stack((bi, tri), axis=1)
        indices = (mix[..., None] % self.mod + self.offset).reshape(-1)
        return torch.from_numpy(self.rows[indices])

    def prefetch(self, ids, b):
        """Optional, once per batch before the first decoder layer."""
        packed = self._lookup(ids, b)
        if self.copy_stream is not None:
            with torch.cuda.stream(self.copy_stream):
                packed = packed.pin_memory().to(self.key.device, non_blocking=True)
        self.pending = (b, packed)

    def _embeddings(self, ids, b):
        if self.pending is None:
            self.prefetch(ids, b)
        batch, packed = self.pending
        self.pending = None
        if batch is not b:
            raise RuntimeError("PLE prefetch consumed out of order")
        if self.copy_stream is not None:
            stream = torch.cuda.current_stream(self.key.device)
            stream.wait_stream(self.copy_stream)
            packed.record_stream(stream)
        blocks = packed.view(-1, 18)
        d = blocks[:, :2].view(torch.float16).float()
        codes = blocks[:, 2:]
        q = torch.cat([codes & 15, codes >> 4], dim=-1)
        return (self.levels[q.long()] * d).view(-1, 2048).to(self.key.dtype)

    def _norm(self, x, name):
        # The GGUF exporter has already added one to each RMS scale.
        v = x.reshape(-1, 4, 2048).float()
        return (v * torch.rsqrt(v.square().mean(-1, keepdim=True) + 1e-6)
                * self.scales[name]).to(x.dtype)

    def _conv(self, x, b):
        slots = torch.as_tensor(b.slots, device=x.device, dtype=torch.long)
        past = self.conv_history.index_select(0, slots)
        if 0 in b.starts:
            fresh = torch.as_tensor(b.starts, device=x.device) == 0
            past.masked_fill_(fresh[:, None, None], 0)
        if x.shape[0] == len(b.slots):
            # One new token per sequence, convolution offsets -9,-6,-3,0.
            src = [past[:, 0], past[:, 3], past[:, 6], x]
            updated = torch.cat([past[:, 1:], x[:, None]], dim=1)
        else:
            # Build packed indices for both the four taps and the next
            # nine-token state. A negative local offset addresses history.
            lens = np.asarray(b.lens, dtype=np.int64)
            starts = lens.cumsum() - lens
            seq = np.repeat(np.arange(len(lens)), lens)
            taps = np.arange(len(x))[None, :] - np.array([[9], [6], [3], [0]])
            tail = starts[:, None] + lens[:, None] + np.arange(-9, 0)

            def packed_idx(i, s):
                local = i - starts[s]
                return np.where(local < 0, len(x) + s * 9 + 9 + local, i)

            gather = np.concatenate((packed_idx(taps, seq).ravel(),
                                     packed_idx(tail, np.arange(len(lens))[:, None]).ravel()))
            joined = torch.cat([x, past.flatten(0, 1)])
            data = joined.index_select(0, torch.as_tensor(gather, device=x.device,
                                                         dtype=torch.long))
            src = data[:4 * len(x)].view(4, len(x), -1)
            updated = data[4 * len(x):].view(-1, 9, 8192)
        self.conv_history.index_copy_(0, slots, updated)
        out = src[0] * self.filt[0]
        for i in range(1, 4):
            out.addcmul_(src[i], self.filt[i])
        return F.silu(out).to(x.dtype)

    def forward(self, x, ids, b):
        emb = self._embeddings(ids, b)
        key = self._norm(F.linear(emb, self.key), "key")
        query = self._norm(x, "query")
        dot = (key.float() * query.float()).sum(-1, keepdim=True) / math.sqrt(2048)
        gate = torch.sigmoid(dot.sign() * dot.abs().clamp_min(1e-6).sqrt())
        value = F.linear(emb, self.value)
        gated = gate.to(x.dtype) * value[:, None, :]
        conv_input = self._norm(gated, "conv").flatten(1)
        return gated.flatten(1) + self._conv(conv_input, b)
