#include "llama.h"
#include <cstdio>
#include <cstring>
#include <exception>
static llama_context *ctx;
static llama_model *model;
static llama_batch batch;
static int vocab, cap, slots;
extern "C" int start_q4(const char *path, int nctx, int seqs, int chunk, int layers) try {
    llama_backend_init();
    auto mp = llama_model_default_params();
    mp.n_gpu_layers = layers;
    model = llama_model_load_from_file(path, mp);
    if (!model) return -1;
    vocab = llama_vocab_n_tokens(llama_model_get_vocab(model));
    auto cp = llama_context_default_params();
    cp.n_ctx = nctx;
    cp.n_seq_max = slots = seqs;
    cp.n_batch = cap = chunk;
    cp.n_ubatch = chunk < 512 ? chunk : 512;
    cp.n_outputs_max = seqs;
    cp.n_outputs_max_per_seq = 1;
    cp.kv_unified = true;
    cp.flash_attn_type = LLAMA_FLASH_ATTN_TYPE_ENABLED;
    cp.n_threads = cp.n_threads_batch = 6;
    ctx = llama_init_from_model(model, cp);
    if (!ctx) return -2;
    batch = llama_batch_init(chunk, 0, 1);
    return vocab;
} catch (const std::exception &e) { fprintf(stderr,"%s\n",e.what()); return -3; }

extern "C" int release_q4(int slot) {
    if (slot < 0 || slot >= slots) return -1;
    return llama_memory_seq_rm(llama_get_memory(ctx),slot,-1,-1) ? 0 : -2;
}

extern "C" int step_q4(int n, int count, int *ids, int *pos, int *seq, float *out) try {
    if (n <= 0 || n > cap || count <= 0 || count > slots) return -1;
    auto mem = llama_get_memory(ctx);
    batch.n_tokens = n;
    int outputs = 0;
    for (int i=0; i<n; ++i) {
        int s = seq[i];
        if (s<0 || s>=slots || ids[i]<0 || ids[i]>=vocab) return -2;
        if (pos[i]==0 && !llama_memory_seq_rm(mem,s,-1,-1)) return -3;
        if ((i==0 || seq[i-1]!=s) && llama_memory_seq_pos_max(mem,s)+1 != pos[i]) return -4;
        batch.token[i]=ids[i];
        batch.pos[i]=pos[i];
        batch.n_seq_id[i]=1;
        batch.seq_id[i][0]=s;
        batch.logits[i]=(i==n-1 || seq[i+1]!=s);
        outputs+=batch.logits[i];
    }
    if (outputs!=count) return -5;
    int rc=llama_decode(ctx,batch);
    if (rc) return 100+rc;
    for (int i=0; i<n; ++i) if (batch.logits[i]) {
        auto row=llama_get_logits_ith(ctx,i);
        if (!row) return -6;
        memcpy(out,row,sizeof(float)*vocab);
        out+=vocab;
    }
    return 0;
} catch (const std::exception &e) { fprintf(stderr,"%s\n",e.what()); return -7; }
